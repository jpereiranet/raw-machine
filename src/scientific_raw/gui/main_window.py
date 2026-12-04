"""Main window for Scientific RAW GUI (1/4 left accordion, 3/4 right preview)."""

from __future__ import annotations

from PySide6.QtCore import Qt, QThreadPool, QTimer
from PySide6.QtWidgets import (
    QMainWindow,
    QMessageBox,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from scientific_raw.gui.preview_service import PreviewResult, PreviewService
from scientific_raw.gui.sections import (
    ColorWbSection,
    DemosaicingSection,
    ExportOutputSection,
    InputCalibrationSection,
    OpticsNoiseToneSection,
    PrecisionExecSection,
)
from scientific_raw.gui.state import GuiSessionState
from scientific_raw.gui.widgets import (
    AccordionContainer,
    AccordionSection,
    HistogramWidget,
    PreviewCanvas,
    ZoomBar,
)
from scientific_raw.gui.workers import FunctionWorker


class ScientificRawMainWindow(QMainWindow):
    """Desktop workbench for Scientific RAW inspection, preview, and export."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Scientific RAW — Workbench")
        self.resize(1360, 860)

        self.state = GuiSessionState(self)
        self.pool = QThreadPool.globalInstance()
        self.preview_service = PreviewService()
        self._preview_generation = 0
        self._has_preview_image = False

        self._preview_timer = QTimer(self)
        self._preview_timer.setSingleShot(True)
        self._preview_timer.setInterval(120)
        self._preview_timer.timeout.connect(self._run_fast_preview)

        splitter = QSplitter(Qt.Orientation.Horizontal, self)
        splitter.setHandleWidth(4)

        # Left 3/4: Histogram (top) + Full-area Preview (center) + ZoomBar (bottom)
        preview_panel = QWidget()
        preview_layout = QVBoxLayout(preview_panel)
        preview_layout.setContentsMargins(6, 6, 6, 6)
        preview_layout.setSpacing(6)

        self.histogram = HistogramWidget()
        self.preview_canvas = PreviewCanvas()
        self.zoom_bar = ZoomBar()

        preview_layout.addWidget(self.histogram, 0)
        preview_layout.addWidget(self.preview_canvas, 1)
        preview_layout.addWidget(self.zoom_bar, 0)
        splitter.addWidget(preview_panel)

        # Right 1/4: Accordion tool sidebar
        self.accordion = AccordionContainer()
        self.accordion.setMinimumWidth(330)
        self._build_sidebar()
        splitter.addWidget(self.accordion)

        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([1020, 340])
        self.setCentralWidget(splitter)

        self._connect_signals()
        self.statusBar().showMessage("Listo. Carga un archivo RAW para comenzar.")

    def _build_sidebar(self) -> None:
        self.input_section = InputCalibrationSection(self.state, self.pool)
        sec_in = AccordionSection("1. Entrada y Calibración", icon_name="folder-open", expanded=True)
        sec_in.set_content_widget(self.input_section)
        self.accordion.add_section(sec_in)

        self.color_section = ColorWbSection(self.state)
        sec_color = AccordionSection("2. Balance de Blancos y Color", icon_name="sun-medium", expanded=False)
        sec_color.set_content_widget(self.color_section)
        self.accordion.add_section(sec_color)

        self.demosaic_section = DemosaicingSection(self.state)
        sec_dem = AccordionSection("3. Demosaicing", icon_name="grid-3x3", expanded=False)
        sec_dem.set_content_widget(self.demosaic_section)
        self.accordion.add_section(sec_dem)

        self.optics_section = OpticsNoiseToneSection(self.state)
        sec_opt = AccordionSection(
            "4. Óptica, Ruido y Tono",
            icon_name="sliders-horizontal",
            expanded=False,
        )
        sec_opt.set_content_widget(self.optics_section)
        self.accordion.add_section(sec_opt)

        self.precision_section = PrecisionExecSection(self.state)
        sec_prec = AccordionSection("5. Precisión y Ejecución", icon_name="cpu", expanded=False)
        sec_prec.set_content_widget(self.precision_section)
        self.accordion.add_section(sec_prec)

        self.export_section = ExportOutputSection(self.state, self.pool)
        sec_exp = AccordionSection("6. Salida y Exportación", icon_name="download", expanded=False)
        sec_exp.set_content_widget(self.export_section)
        self.accordion.add_section(sec_exp)

    def _connect_signals(self) -> None:
        self.zoom_bar.zoom_percent_selected.connect(self.preview_canvas.set_zoom_percent)
        self.zoom_bar.fit_requested.connect(self.preview_canvas.fit_to_view)
        self.preview_canvas.zoom_percent_changed.connect(self.zoom_bar.sync_zoom_percent)

        self.input_section.raw_selected.connect(self._on_new_raw_selected)
        self.state.preview_requested.connect(self._schedule_preview)
        self.state.status_message.connect(self.statusBar().showMessage)
        self.state.error_occurred.connect(self._on_error)

    def _on_new_raw_selected(self) -> None:
        self._has_preview_image = False
        self.preview_service.invalidate()
        self._schedule_preview()

    def _schedule_preview(self) -> None:
        if self.state.raw_path is not None:
            self._preview_timer.start()

    def _run_fast_preview(self) -> None:
        raw_path = self.state.raw_path
        if raw_path is None:
            return
        self._preview_generation += 1
        gen = self._preview_generation
        p = self.state.params

        worker = FunctionWorker(
            self.preview_service.render_fast_preview,
            raw_path,
            manifest_path=self.state.manifest_path,
            profile_path=self.state.profile_path,
            wb_mode=p.wb_mode,
            exposure_ev=p.exposure_ev,
            signals_parent=self,
        )
        worker.signals.finished.connect(lambda res: self._on_preview_ready(gen, res))
        worker.signals.error.connect(self.state.error_occurred.emit)
        self.pool.start(worker)

    def _on_preview_ready(self, generation: int, result: PreviewResult) -> None:
        if generation != self._preview_generation:
            return
        reset_zoom = not self._has_preview_image
        self._has_preview_image = True
        self.preview_canvas.set_image(result.display_rgb_u8, reset_zoom=reset_zoom)
        self.histogram.update_from_rgb(
            result.linear_rgb,
            below_zero_fraction=result.below_zero_fraction,
            above_one_fraction=result.above_one_fraction,
        )
        h, w = result.display_rgb_u8.shape[:2]
        self.zoom_bar.set_status_text(f"Preview rápida (superpixel): {w}×{h} px")
        self.statusBar().showMessage("Vista previa actualizada.")

    def _on_error(self, message: str) -> None:
        first_line = message.strip().splitlines()[0] if message.strip() else "Error desconocido"
        self.statusBar().showMessage(f"Error: {first_line}")
        QMessageBox.critical(self, "Error en Scientific RAW", first_line)
