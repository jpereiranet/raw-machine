"""Optional capture of Qt messages. The only module of the package that needs PySide6."""

from __future__ import annotations

import sys
from collections.abc import Callable

from PySide6.QtCore import (
    QCoreApplication,
    QEvent,
    QMessageLogContext,
    QObject,
    QtMsgType,
    qInstallMessageHandler,
)
from PySide6.QtWidgets import QMessageBox

from metron_evidence.capture import CurrentRecorder
from metron_evidence.otlp import Severity
from metron_evidence.recorder import EvidenceRecorder

_SEVERITIES = {
    QtMsgType.QtWarningMsg: Severity.WARN,
    QtMsgType.QtCriticalMsg: Severity.ERROR,
    QtMsgType.QtFatalMsg: Severity.FATAL,
}


def install_qt_capture(current: CurrentRecorder) -> Callable[[], None]:
    """Record Qt warnings and errors; return the function that restores the previous handler."""

    def handler(kind: QtMsgType, context: QMessageLogContext, message: str) -> None:
        severity = _SEVERITIES.get(kind)
        recorder = current()
        if severity is not None and recorder is not None:
            recorder.log(
                "system.qt",
                severity,
                message,
                params={"category": getattr(context, "category", None) or "default"},
                origin="system",
                category="system",
            )
        if callable(previous):
            previous(kind, context, message)
        elif sys.stderr is not None:
            print(message, file=sys.stderr)

    previous = qInstallMessageHandler(handler)

    def restore() -> None:
        qInstallMessageHandler(previous)

    return restore


class _DialogRecorder(QObject):
    """Record what each message box said and which button closed it."""

    def __init__(self, current: CurrentRecorder) -> None:
        super().__init__()
        self._current = current

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802 - Qt
        kind = event.type()
        if (
            kind in (QEvent.Type.Show, QEvent.Type.Hide)
            and isinstance(watched, QMessageBox)
            and (recorder := self._current())
        ):
            self._record(recorder, watched, kind == QEvent.Type.Show)
        return False

    def _record(self, recorder: EvidenceRecorder, box: QMessageBox, shown: bool) -> None:
        icons = {
            QMessageBox.Icon.Warning: Severity.WARN,
            QMessageBox.Icon.Critical: Severity.ERROR,
        }
        params = {"title": box.windowTitle()}
        text = " ".join(part for part in (box.text(), box.informativeText()) if part)
        if shown:
            event, severity = "system.dialog_shown", icons.get(box.icon(), Severity.INFO)
        else:
            button = box.clickedButton()
            event, severity = "system.dialog_closed", Severity.INFO
            params["button"] = button.text().replace("&", "") if button else ""
        recorder.log(event, severity, text or params["title"], params=params, category="system")


def install_dialog_capture(current: CurrentRecorder) -> Callable[[], None]:
    """Record message boxes of the running application; return the function that stops it."""
    application = QCoreApplication.instance()
    if application is None:
        return lambda: None
    watcher = _DialogRecorder(current)
    application.installEventFilter(watcher)

    def restore() -> None:
        application.removeEventFilter(watcher)

    return restore
