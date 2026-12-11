"""Background QThreadPool workers for non-blocking RAW inspection, preview, and export."""

from __future__ import annotations

import traceback
from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QObject, QRunnable, Signal
import shiboken6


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

    def run(self) -> None:
        """Run the callable and emit finished or error."""
        try:
            result = self.fn(*self.args, **self.kwargs)
        except Exception as exc:  # noqa: BLE001
            tb = traceback.format_exc()
            self._emit("error", f"{exc}\n{tb}")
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
