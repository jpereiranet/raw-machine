"""Show in the window the exceptions that Qt would only print to the terminal."""

from __future__ import annotations

import sys
import traceback
from collections.abc import Callable
from types import TracebackType

from PySide6.QtCore import QObject, Qt, Signal


class UnhandledErrorReporter(QObject):
    """A ``sys.excepthook`` that also hands the error to the window.

    PySide prints an exception raised in a slot and carries on, so without this the action
    silently does nothing. The report is queued: it reaches the window on its own thread and
    after the failing slot has returned.
    """

    raised = Signal(str)

    def __init__(self, show: Callable[[str], None], parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._show = show
        # A slot that fails on every repaint must not pile up one dialog per failure.
        self._pending: set[str] = set()
        self._previous = sys.excepthook
        self.raised.connect(self._deliver, Qt.ConnectionType.QueuedConnection)

    def install(self) -> None:
        self._previous = sys.excepthook
        sys.excepthook = self._hook

    def uninstall(self) -> None:
        sys.excepthook = self._previous

    def _hook(
        self,
        exc_type: type[BaseException],
        exc: BaseException,
        tb: TracebackType | None,
    ) -> None:
        self._previous(exc_type, exc, tb)
        if not issubclass(exc_type, Exception):
            return
        summary = f"{exc_type.__name__}: {exc}"
        if summary in self._pending:
            return
        self._pending.add(summary)
        self.raised.emit(f"{summary}\n{''.join(traceback.format_exception(exc_type, exc, tb))}")

    def _deliver(self, message: str) -> None:
        try:
            self._show(message)
        finally:
            self._pending.discard(message.split("\n", 1)[0])
