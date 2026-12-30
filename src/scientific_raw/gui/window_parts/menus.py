"""Main window: File and compute menus, recent files and language."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtGui import (
    QAction,
    QActionGroup,
    QDragEnterEvent,
    QDropEvent,
    QKeySequence,
)
from PySide6.QtWidgets import (
    QApplication,
    QGraphicsView,
    QLineEdit,
    QMenu,
    QPlainTextEdit,
)

from scientific_raw.core.output_guard import RAW_EXTENSIONS
from scientific_raw.execution.device import (
    COMPUTE_DEVICES,
    device_report,
    set_preferred_device,
)
from scientific_raw.gui import window_settings
from scientific_raw.gui.window_parts.attributes import WindowAttributes
from scientific_raw.i18n import (
    bind_ui_id,
    get_translation_manager,
    tr_ui,
)

_CTX = "MainWindow"


class MenuActions(WindowAttributes):
    """Main window: File and compute menus, recent files and language."""

    def _build_file_menu(self) -> None:
        self.file_menu = QMenu(tr_ui(_CTX, "menu.file", "File"), self)
        bind_ui_id(self.file_menu, "menu.file")
        self.menuBar().insertMenu(self.menuBar().actions()[0], self.file_menu)

        self.open_raw_action = self.file_menu.addAction(
            tr_ui(_CTX, "menu.file.open_raw", "Open RAW…")
        )
        bind_ui_id(self.open_raw_action, "menu.file.open_raw")
        self.open_raw_action.setShortcut(QKeySequence("Ctrl+O"))
        self.open_raw_action.triggered.connect(lambda: self.input_section.raw_btn.click())

        self.recent_menu = self.file_menu.addMenu(
            tr_ui(_CTX, "menu.file.recent", "Recent RAW files")
        )
        bind_ui_id(self.recent_menu, "menu.file.recent")
        self.file_menu.aboutToShow.connect(self._fill_recent_menu)
        self._fill_recent_menu()

        self.file_menu.addSeparator()
        self.load_recipe_action = self.file_menu.addAction(
            tr_ui(_CTX, "menu.file.load_recipe", "Load recipe…")
        )
        bind_ui_id(self.load_recipe_action, "menu.file.load_recipe")
        self.load_recipe_action.setShortcut(QKeySequence("Ctrl+Shift+O"))
        self.load_recipe_action.triggered.connect(
            lambda: self.chart_controls.load_recipe_button.click()
        )
        self.save_recipe_action = self.file_menu.addAction(
            tr_ui(_CTX, "menu.file.save_recipe", "Save recipe…")
        )
        bind_ui_id(self.save_recipe_action, "menu.file.save_recipe")
        self.save_recipe_action.setShortcut(QKeySequence("Ctrl+S"))
        self.save_recipe_action.triggered.connect(
            lambda: self.chart_controls.save_recipe_button.click()
        )
        self.export_action = self.file_menu.addAction(
            tr_ui(_CTX, "menu.file.export", "Process and Export…")
        )
        bind_ui_id(self.export_action, "menu.file.export")
        self.export_action.setShortcut(QKeySequence("Ctrl+E"))
        self.export_action.triggered.connect(lambda: self.export_section.export_btn.click())

        self.file_menu.addSeparator()
        self.quit_action = self.file_menu.addAction(tr_ui(_CTX, "menu.file.quit", "Quit"))
        bind_ui_id(self.quit_action, "menu.file.quit")
        self.quit_action.setShortcut(QKeySequence("Ctrl+Q"))
        self.quit_action.triggered.connect(self.close)

        self.batch_action.setShortcut(QKeySequence("Ctrl+B"))
        self.preferences_action.setShortcut(QKeySequence("Ctrl+,"))
        self.state.raw_loaded.connect(self._remember_raw_file)

    def _remember_raw_file(self, _report: object) -> None:
        if self.state.raw_path is not None:
            window_settings.add_recent_raw_file(self.state.raw_path)

    def _fill_recent_menu(self) -> None:
        self.recent_menu.clear()
        recent = window_settings.recent_raw_files()
        self.recent_menu.setEnabled(bool(recent))
        for path in recent:
            action = self.recent_menu.addAction(path.replace("&", "&&"))
            action.triggered.connect(lambda _checked=False, p=path: self._open_recent_raw(p))
        if recent:
            self.recent_menu.addSeparator()
            clear = self.recent_menu.addAction(tr_ui(_CTX, "menu.file.recent.clear", "Clear list"))
            clear.triggered.connect(window_settings.clear_recent_raw_files)

    def _open_recent_raw(self, path: str) -> None:
        if not Path(path).is_file():
            window_settings.remove_recent_raw_file(path)
            self._warning(
                tr_ui(_CTX, "recent.missing", "The file no longer exists: {path}").format(path=path)
            )
            return
        self.input_section.start_raw_path(Path(path))

    def _accept_dropped_raw_files(self) -> None:
        """Plots and read-only fields accept drops they ignore, which would keep a file from the window."""
        self.setAcceptDrops(True)
        for view in self.findChildren(QGraphicsView):
            view.setAcceptDrops(False)
            view.viewport().setAcceptDrops(False)
        for field in (*self.findChildren(QLineEdit), *self.findChildren(QPlainTextEdit)):
            if field.isReadOnly():
                field.setAcceptDrops(False)
                if isinstance(field, QPlainTextEdit):
                    field.viewport().setAcceptDrops(False)

    @staticmethod
    def _dropped_raw(event: QDragEnterEvent | QDropEvent) -> Path | None:
        urls = event.mimeData().urls()
        if len(urls) != 1 or not urls[0].isLocalFile():
            return None
        path = Path(urls[0].toLocalFile())
        return path if path.suffix.lower() in RAW_EXTENSIONS else None

    def _build_compute_menu(self) -> None:
        """Options > Compute device: one choice for every process of the application."""
        self.compute_menu = self.options_menu.addMenu("")
        bind_ui_id(self.compute_menu, "menu.options.compute")
        self.compute_menu.setToolTipsVisible(True)
        group = QActionGroup(self)
        self._compute_actions: dict[str, QAction] = {}
        for device in COMPUTE_DEVICES:
            action = QAction("", self, checkable=True)
            bind_ui_id(action, f"menu.options.compute.{device}")
            action.triggered.connect(lambda _checked, d=device: self.choose_compute_device(d))
            group.addAction(action)
            self.compute_menu.addAction(action)
            self._compute_actions[device] = action
        self.sync_compute_device()

    def sync_compute_device(self) -> None:
        """Show the detected GPU and the device in use in the menu."""
        report = device_report()
        gpu = self._compute_actions["gpu"]
        self.compute_menu.setTitle(tr_ui(_CTX, "menu.options.compute", "Compute device"))
        if report["gpu_available"]:
            gpu.setText(
                tr_ui(_CTX, "menu.options.compute.gpu", "GPU: {name} ({memory} GB)").format(
                    name=report["gpu_name"], memory=round(report["gpu_vram_bytes"] / 2**30)
                )
            )
            gpu.setToolTip("")
        else:
            gpu.setText(tr_ui(_CTX, "menu.options.compute.no_gpu", "GPU: none compatible detected"))
            gpu.setToolTip(str(report["gpu_unavailable_reason"]))
        gpu.setEnabled(report["gpu_available"])
        self._compute_actions["cpu"].setText(tr_ui(_CTX, "menu.options.compute.cpu", "CPU"))
        self._compute_actions[report["in_use"]].setChecked(True)

    def choose_compute_device(self, device: str) -> None:
        """The user's choice in the menu, kept for the next sessions."""
        set_preferred_device(device, persist=True)
        self.sync_compute_device()
        self._log_compute_device()
        self.state.notify_params_changed()

    def _log_compute_device(self) -> None:
        report = device_report()
        if report["in_use"] == "gpu":
            self._log(
                tr_ui(_CTX, "compute.log_gpu", "Compute device: GPU, {name}.").format(
                    name=report["gpu_name"]
                )
            )
        elif report["preferred"] == "gpu":
            self._log(
                tr_ui(
                    _CTX,
                    "compute.log_no_gpu",
                    "Compute device: CPU, because no compatible GPU was detected ({reason}).",
                ).format(reason=report["gpu_unavailable_reason"])
            )
        else:
            self._log(tr_ui(_CTX, "compute.log_cpu", "Compute device: CPU."))

    def _switch_language(self, lang: str) -> None:
        get_translation_manager().apply_language(lang, QApplication.instance())
