"""Non-blocking modal display for tracked background work."""

from PySide6.QtCore import QEvent, Qt
from PySide6.QtWidgets import QDialog, QLabel, QProgressBar, QVBoxLayout, QWidget

from scientific_raw.i18n import bind_ui_id, tr_ui

_CTX = "TaskDialog"


class TaskDialog(QDialog):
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
        self.retranslate_ui()

    def changeEvent(self, event: QEvent) -> None:
        if event.type() == QEvent.Type.LanguageChange:
            self.retranslate_ui()
        super().changeEvent(event)

    def retranslate_ui(self) -> None:
        self.setWindowTitle(tr_ui(_CTX, "task_dialog.window_title", "Working"))

    def reject(self) -> None:
        """Escape must not dismiss an operation that is still running."""

    def show_progress(self, progress: dict | None) -> None:
        if not progress or progress.get("total") is None:
            self.progress.setRange(0, 0)
            return
        total = progress["total"]
        self.progress.setRange(0, max(1, total))
        self.progress.setValue(progress["completed"])
