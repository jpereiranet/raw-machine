"""Background QThreadPool workers for non-blocking RAW inspection, preview, and export."""

from __future__ import annotations

import errno
import logging
import traceback
from collections.abc import Callable
from typing import Any

import shiboken6
from PySide6.QtCore import QObject, QRunnable, Signal

from scientific_raw.core.errors import ErrorCode, ScientificRawError
from scientific_raw.execution.cancellation import active_cancellation_token
from scientific_raw.i18n import tr_ui

_CTX = "FunctionWorker"
_logger = logging.getLogger(__name__)
#: Start of the error message of a task that stopped because it was asked to.
CANCELLED_PREFIX = "[CANCELLED]"
_WINDOWS_DISK_FULL = (39, 112)  # ERROR_HANDLE_DISK_FULL, ERROR_DISK_FULL


def _is_disk_full(exc: BaseException) -> bool:
    return isinstance(exc, OSError) and (
        exc.errno == errno.ENOSPC or getattr(exc, "winerror", None) in _WINDOWS_DISK_FULL
    )


def _error_message(exc: Exception) -> str:
    """Text for the window; only unexpected failures carry their traceback."""
    if _is_disk_full(exc):
        _logger.debug("Disk full", exc_info=exc)
        return tr_ui(
            _CTX,
            "worker.err_disk_full",
            "Not enough disk space. Free some space or choose another temporary "
            "directory in Options → Preferences.",
        )
    return f"{exc}\n{traceback.format_exc()}"


class WorkerSignals(QObject):
    """Qt signals emitted by a background FunctionWorker."""

    finished = Signal(object)
    error = Signal(str)


class FunctionWorker(QRunnable):
    """Execute a pure Python scientific callable on a background Qt worker thread."""

    def __init__(
        self,
        fn: Callable[..., Any],
        *args: Any,
        signals_parent: QObject | None = None,
        **kwargs: Any,
    ) -> None:
        super().__init__()
        self.fn = fn
        self.args = args
        self.kwargs = kwargs
        self.signals = WorkerSignals(signals_parent)
        self.cancelled = False
        #: Token of the tracked task; the callable sees it through the execution context.
        self.token: Any | None = None

    def run(self) -> None:
        """Run the callable and emit finished or error."""
        self.cancelled = False
        try:
            with active_cancellation_token(self.token):
                result = self.fn(*self.args, **self.kwargs)
        except Exception as exc:  # noqa: BLE001
            self.cancelled = (
                isinstance(exc, InterruptedError)
                or (isinstance(exc, ScientificRawError) and exc.code == ErrorCode.CANCELLED)
                or bool(self.token is not None and self.token.is_cancelled())
            )
            if self.cancelled:
                _logger.info("Task cancelled", exc_info=exc)
                text = str(exc).removeprefix(CANCELLED_PREFIX).strip()
                self._emit("error", f"{CANCELLED_PREFIX} {text}")
            else:
                self._emit("error", _error_message(exc))
        else:
            self._emit("finished", result)

    def _emit(self, name: str, value: Any) -> None:
        """The owning window may have been destroyed while work was running."""
        if not shiboken6.isValid(self.signals):
            return
        try:
            getattr(self.signals, name).emit(value)
        except RuntimeError:
            if shiboken6.isValid(self.signals):
                raise
