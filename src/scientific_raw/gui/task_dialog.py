"""Non-blocking modal display for tracked background work."""

from PySide6.QtCore import QEvent, Qt, Signal
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from scientific_raw.i18n import bind_ui_id, tr_ui

_CTX = "TaskDialog"


class TaskDialog(QDialog):
    cancel_requested = Signal()
    quit_requested = Signal()

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setWindowModality(Qt.WindowModality.WindowModal)
        self.setWindowFlag(Qt.WindowType.WindowCloseButtonHint, False)
        self.label = bind_ui_id(QLabel(self), "task_dialog.label")
        self.label.setWordWrap(True)
        self.progress = QProgressBar(self)
        self.progress.setRange(0, 0)
        layout = QVBoxLayout(self)
        layout.addWidget(self.label)
        layout.addWidget(self.progress)
        self.quit_button = bind_ui_id(QPushButton(self), "task_dialog.force_quit")
        self.cancel_button = bind_ui_id(QPushButton(self), "task_dialog.cancel")
        buttons = QHBoxLayout()
        buttons.addWidget(self.quit_button)
        buttons.addStretch()
        buttons.addWidget(self.cancel_button)
        layout.addLayout(buttons)
        # Enter must not close the application by accident.
        for button in (self.quit_button, self.cancel_button):
            button.setAutoDefault(False)
        self.cancel_button.clicked.connect(self.cancel_requested)
        self.quit_button.clicked.connect(self.quit_requested)
        self._cancelling = False
        self.retranslate_ui()

    def changeEvent(self, event: QEvent) -> None:
        if event.type() == QEvent.Type.LanguageChange:
            self.retranslate_ui()
        super().changeEvent(event)

    def retranslate_ui(self) -> None:
        self.setWindowTitle(tr_ui(_CTX, "task_dialog.window_title", "Working"))
        self.cancel_button.setText(tr_ui(_CTX, "task_dialog.cancel", "Cancel"))
        self.quit_button.setText(tr_ui(_CTX, "task_dialog.force_quit", "Close application"))
        if self._cancelling:
            self.label.setText(self._cancelling_text())

    @staticmethod
    def _cancelling_text() -> str:
        return tr_ui(
            _CTX, "task_dialog.cancelling", "Cancelling… waiting for the current step to end."
        )

    def set_cancelling(self, cancelling: bool) -> None:
        self._cancelling = cancelling
        self.cancel_button.setEnabled(not cancelling)
        if cancelling:
            self.label.setText(self._cancelling_text())

    def reject(self) -> None:
        """Escape asks the task to stop; the dialog stays until it has."""
        if self.cancel_button.isEnabled():
            self.cancel_requested.emit()

    def show_progress(self, progress: dict | None) -> None:
        if not progress or progress.get("total") is None:
            self.progress.setRange(0, 0)
            return
        total = progress["total"]
        self.progress.setRange(0, max(1, total))
        self.progress.setValue(progress["completed"])
