"""Cooperative cancellation and temporary-file cleanup (H11, OPS-005)."""

from __future__ import annotations

import threading
from pathlib import Path

from scientific_raw.core.errors import ErrorCode, ScientificRawError


class CancellationToken:
    """Thread-safe cooperative cancellation token with temp-file cleanup."""

    def __init__(self) -> None:
        self._event = threading.Event()
        self._temp_paths: list[Path] = []
        self._lock = threading.Lock()

    def cancel(self) -> None:
        """Signal cancellation."""
        self._event.set()

    def is_cancelled(self) -> bool:
        """Return True if cancellation has been requested."""
        return self._event.is_set()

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
        if self._event.is_set():
            self.cleanup_temps()
            raise ScientificRawError(
                ErrorCode.CANCELLED,
                "Execution cancelled by user or caller",
            )
