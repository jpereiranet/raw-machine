"""Cooperative cancellation and temporary-file cleanup (H11, OPS-005)."""

from __future__ import annotations

import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
from typing import Any

from scientific_raw.core.errors import ErrorCode, ScientificRawError

_ACTIVE_TOKEN: ContextVar[Any | None] = ContextVar(
    "scientific_raw_active_cancellation_token", default=None
)


def current_cancellation_token() -> Any | None:
    """Return the active CancellationToken in the current execution context, if any."""
    return _ACTIVE_TOKEN.get()


@contextmanager
def active_cancellation_token(token: Any | None) -> Iterator[None]:
    """Bind ``token`` to the current context for nested tiled operators."""
    if token is None:
        yield
        return
    ctx_token = _ACTIVE_TOKEN.set(token)
    try:
        yield
    finally:
        _ACTIVE_TOKEN.reset(ctx_token)


def check_cancelled() -> None:
    """Stop here if the task running in this context was asked to."""
    token = _ACTIVE_TOKEN.get()
    if token is not None and hasattr(token, "check"):
        token.check()


class CancellationToken:
    """Thread-safe cooperative cancellation token with temp-file cleanup."""

    def __init__(self, *, commit_on_publish: bool = False) -> None:
        """``commit_on_publish``: once an output file is in place, finish instead of stopping."""
        self._commit_on_publish = commit_on_publish
        self._published = False
        self._event = threading.Event()
        self._temp_paths: list[Path] = []
        self._lock = threading.Lock()

    def cancel(self) -> None:
        """Signal cancellation."""
        self._event.set()

    def is_cancelled(self) -> bool:
        """Return True if cancellation has been requested."""
        return self._event.is_set()

    def published(self) -> None:
        """An output file has just been published; stopping now would leave half a result."""
        if self._commit_on_publish:
            self._published = True

    def register_temp_path(self, path: Path) -> None:
        """Register a temporary file to be removed if cancelled."""
        with self._lock:
            self._temp_paths.append(path)

    def cleanup_temps(self) -> None:
        """Remove registered temporary files safely without raising on missing files."""
        with self._lock:
            paths = list(self._temp_paths)
            self._temp_paths.clear()
        for p in paths:
            try:
                if p.exists():
                    p.unlink()
            except OSError:
                pass

    def check(self) -> None:
        """Raise CANCELLED and clean up registered temp files if cancelled."""
        if self._event.is_set() and not self._published:
            self.cleanup_temps()
            raise ScientificRawError(
                ErrorCode.CANCELLED,
                "Execution cancelled by user or caller",
            )


class CallbackCancellationToken(CancellationToken):
    """Token for a caller that has its own cancellation test and way of stopping."""

    def __init__(self, cancelled: Callable[[], bool], stop: Callable[[], None]) -> None:
        super().__init__()
        self._cancelled = cancelled
        self._stop = stop

    def is_cancelled(self) -> bool:
        return self._cancelled()

    def check(self) -> None:
        """Clean up registered temp files and let ``stop`` raise if cancelled."""
        if self._cancelled():
            self.cleanup_temps()
        self._stop()
