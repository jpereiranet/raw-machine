"""Visual feedback and agent-guided UI highlighting for Scientific RAW (PySide6 + MCP)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from PySide6.QtCore import QEasingCurve, QObject, QPropertyAnimation, QTimer
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QGraphicsDropShadowEffect,
    QScrollArea,
    QWidget,
)

from scientific_raw.i18n import bind_ui_id, tr_ui

_CTX = "AgentUiHighlighter"

HIGHLIGHT_MODES: tuple[str, ...] = ("active", "review", "warning", "ok")

_MODE_COLOR_HEX: dict[str, str] = {
    "active": "#38bdf8",
    "review": "#fbbf24",
    "warning": "#f87171",
    "ok": "#4ade80",
}

AGENT_HIGHLIGHT_QSS = """
QLabel[agentHighlight="active"] {
    color: #38bdf8;
    font-weight: 700;
}
QLabel[agentHighlight="review"] {
    color: #fbbf24;
    font-weight: 700;
}
QLabel[agentHighlight="warning"] {
    color: #f87171;
    font-weight: 700;
}
QLabel[agentHighlight="ok"] {
    color: #4ade80;
    font-weight: 700;
}
QLineEdit[agentHighlight="active"],
QSpinBox[agentHighlight="active"],
QDoubleSpinBox[agentHighlight="active"],
QComboBox[agentHighlight="active"],
QCheckBox[agentHighlight="active"],
QPushButton[agentHighlight="active"] {
    border: 2px solid #38bdf8;
    border-radius: 4px;
}
QLineEdit[agentHighlight="review"],
QSpinBox[agentHighlight="review"],
QDoubleSpinBox[agentHighlight="review"],
QComboBox[agentHighlight="review"],
QCheckBox[agentHighlight="review"],
QPushButton[agentHighlight="review"] {
    border: 2px solid #fbbf24;
    border-radius: 4px;
}
QLineEdit[agentHighlight="warning"],
QSpinBox[agentHighlight="warning"],
QDoubleSpinBox[agentHighlight="warning"],
QComboBox[agentHighlight="warning"],
QCheckBox[agentHighlight="warning"],
QPushButton[agentHighlight="warning"] {
    border: 2px solid #f87171;
    border-radius: 4px;
}
QLineEdit[agentHighlight="ok"],
QSpinBox[agentHighlight="ok"],
QDoubleSpinBox[agentHighlight="ok"],
QComboBox[agentHighlight="ok"],
QCheckBox[agentHighlight="ok"],
QPushButton[agentHighlight="ok"] {
    border: 2px solid #4ade80;
    border-radius: 4px;
}
"""

# Mapping from MCP tool name -> (accordion section_key, optional semantic element_id to pulse)
TOOL_TO_UI_TARGET: dict[str, tuple[str, str | None]] = {
    "list_lens_profiles": ("optics", "optics.lens_load"),
    "estimate_manual_lca": ("optics", "optics.aberration_apply"),
    "analyze_manual_lca": ("optics", "optics.lca_analyze"),
    "copy_manual_lens": ("optics", "optics.manual_copy_cal"),
    "get_camera_data_status": ("input", "input.catalog_status"),
    "update_camera_data": ("input", "input.catalog_update"),
    "set_catalog_offline": ("input", "input.catalog_offline"),
    "load_raw_file": ("input", "input.raw_btn"),
    "load_calibration_manifest": ("input", "input.manifest_btn"),
    "load_dcp_profile": ("input", "input.dcp_btn"),
    "validate_calibration": ("input", "input.info_label"),
    "select_chart_and_place_roi": ("chart", "chart.place_button"),
    "load_cgats_reference": ("chart", "chart.cgats_button"),
    "measure_chart_cfa": ("chart", "chart.measure_button"),
    "diagnose_chart_wb": ("color_wb", "color_wb.fine_tuning_btn"),
    "apply_chart_wb": ("color_wb", "color_wb.fine_tuning_btn"),
    "diagnose_chart_tone": ("tone", "tone.fine_tuning_btn"),
    "apply_chart_tone": ("tone", "tone.fine_tuning_btn"),
    "develop_and_export": ("export", "export.export_btn"),
    "audit_batch_job": ("export", "export.batch_btn"),
    "start_batch_job": ("export", "export.batch_btn"),
    "get_batch_status": ("export", "export.batch_btn"),
    "cancel_batch_job": ("export", "export.batch_btn"),
    "render_high_fidelity_preview": ("chart", "chart.hfp_button"),
    "analyze_detail": ("detail", "detail.analyze_btn"),
    "get_detail_analysis": ("detail", "detail.map_combo"),
    "cancel_detail_analysis": ("detail", "detail.cancel_btn"),
    "cancel_task": ("export", "task_dialog.cancel"),
    "export_detail_analysis": ("detail", "detail.export_btn"),
    "render_sharpness_loupe": ("sharpness", "sharpen.loupe_button"),
}


@dataclass(slots=True)
class RegisteredUiElement:
    """Semantic UI element registered for agent highlighting and pulsing."""

    element_id: str
    widget: QWidget
    section_key: str
    label: str
    kind: str = "control"
    original_tooltip: str | None = None


def _repolish(widget: QWidget) -> None:
    style = widget.style()
    if style is not None:
        style.unpolish(widget)
        style.polish(widget)
    widget.update()


def _scroll_to_widget(widget: QWidget) -> None:
    parent = widget.parentWidget()
    while parent is not None:
        if isinstance(parent, QScrollArea):
            parent.ensureWidgetVisible(widget)
            return
        parent = parent.parentWidget()


class AgentUiHighlighter(QObject):
    """Coordinates follow-along accordion expansion, halo pulses, and element highlights."""

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._elements: dict[str, RegisteredUiElement] = {}
        self._sections: dict[str, Any] = {}
        self._follow_agent: bool = True
        self._active_highlights: set[str] = set()
        self._active_animations: dict[
            str, tuple[QPropertyAnimation, QGraphicsDropShadowEffect]
        ] = {}

    @property
    def follow_agent(self) -> bool:
        return self._follow_agent

    def set_follow_agent(self, enabled: bool) -> None:
        self._follow_agent = bool(enabled)

    def register_section(self, section_key: str, accordion_section: Any) -> None:
        self._sections[section_key] = accordion_section

    def register_widget(
        self,
        element_id: str,
        widget: QWidget | None,
        *,
        section_key: str,
        label: str,
        kind: str = "control",
    ) -> None:
        if widget is None:
            return
        bind_ui_id(widget, element_id)
        self._elements[element_id] = RegisteredUiElement(
            element_id=element_id,
            widget=widget,
            section_key=section_key,
            label=label,
            kind=kind,
            original_tooltip=widget.toolTip(),
        )

    def list_elements(self, *, section_key: str | None = None) -> list[dict[str, str]]:
        items: list[dict[str, str]] = []
        for elem in self._elements.values():
            if section_key is not None and elem.section_key != section_key:
                continue
            items.append(
                {
                    "element_id": elem.element_id,
                    "section_key": elem.section_key,
                    "label": elem.label,
                    "kind": elem.kind,
                }
            )
        items.sort(key=lambda d: (d["section_key"], d["element_id"]))
        return items

    def focus_section(self, section_key: str | None, *, force: bool = False) -> bool:
        if not section_key:
            return False
        if not force and not self._follow_agent:
            return False
        sec = self._sections.get(section_key)
        if sec is None:
            return False
        toggle_btn = getattr(sec, "toggle_btn", None)
        if toggle_btn is not None and not toggle_btn.isChecked():
            toggle_btn.setChecked(True)
        return True

    def on_tool_started(self, tool_name: str, stage_key: str) -> None:
        mapped_section, element_id = TOOL_TO_UI_TARGET.get(tool_name, (stage_key, None))
        self.focus_section(mapped_section)
        if element_id and element_id in self._elements:
            self._set_element_highlight(
                element_id,
                "active",
                note=tr_ui(
                    _CTX,
                    "highlighter.status_running_tool",
                    "Running {tool_name}",
                ).format(tool_name=tool_name),
            )

    def on_tool_finished(self, tool_name: str, stage_key: str, success: bool) -> None:
        mapped_section, element_id = TOOL_TO_UI_TARGET.get(tool_name, (stage_key, None))
        if not element_id or element_id not in self._elements:
            return
        self.focus_section(mapped_section)
        color = "#4ade80" if success else "#f87171"
        self.pulse_element(element_id, duration_ms=900, color_hex=color)
        QTimer.singleShot(950, lambda eid=element_id: self._clear_if_active(eid))

    def _clear_if_active(self, element_id: str) -> None:
        elem = self._elements.get(element_id)
        if elem is None:
            return
        try:
            if elem.widget.property("agentHighlight") == "active":
                self._clear_single(elem)
        except RuntimeError:
            pass

    def pulse_element(
        self,
        element_id: str,
        *,
        duration_ms: int = 900,
        color_hex: str = "#38bdf8",
    ) -> bool:
        elem = self._elements.get(element_id)
        if elem is None:
            return False
        widget = elem.widget
        try:
            existing_anim = self._active_animations.pop(element_id, None)
            if existing_anim is not None:
                existing_anim[0].stop()

            effect = QGraphicsDropShadowEffect(widget)
            effect.setOffset(0.0, 0.0)
            effect.setColor(QColor(color_hex))
            effect.setBlurRadius(22.0)
            widget.setGraphicsEffect(effect)

            anim = QPropertyAnimation(effect, b"blurRadius", widget)
            anim.setDuration(max(200, int(duration_ms)))
            anim.setStartValue(24.0)
            anim.setEndValue(0.0)
            anim.setEasingCurve(QEasingCurve.Type.OutCubic)

            def _cleanup() -> None:
                self._active_animations.pop(element_id, None)
                try:
                    if widget.graphicsEffect() is effect:
                        widget.setGraphicsEffect(None)  # type: ignore[arg-type]
                except RuntimeError:
                    pass

            anim.finished.connect(_cleanup)
            self._active_animations[element_id] = (anim, effect)
            anim.start()
        except RuntimeError:
            return False
        return True

    def highlight_elements(
        self,
        element_ids: list[str],
        *,
        mode: str = "review",
        section_key: str | None = None,
        note: str | None = None,
        clear_previous: bool = False,
        pulse: bool = True,
    ) -> dict[str, Any]:
        resolved_mode = mode if mode in HIGHLIGHT_MODES else "review"
        if clear_previous:
            self.clear_highlights()

        expanded_section = self.focus_section(section_key)
        highlighted: list[str] = []
        unknown_ids: list[str] = []
        scrolled = False

        for eid in element_ids:
            if eid not in self._elements:
                unknown_ids.append(eid)
                continue
            self._set_element_highlight(eid, resolved_mode, note=note)
            highlighted.append(eid)
            if not scrolled:
                try:
                    _scroll_to_widget(self._elements[eid].widget)
                    scrolled = True
                except RuntimeError:
                    pass
            if pulse:
                self.pulse_element(
                    eid,
                    duration_ms=850,
                    color_hex=_MODE_COLOR_HEX.get(resolved_mode, "#fbbf24"),
                )

        return {
            "applied": True,
            "mode": resolved_mode,
            "section_key": section_key,
            "expanded_section": expanded_section,
            "highlighted": highlighted,
            "unknown_ids": unknown_ids,
        }

    def _set_element_highlight(
        self,
        element_id: str,
        mode: str,
        *,
        note: str | None = None,
    ) -> None:
        elem = self._elements[element_id]
        widget = elem.widget
        try:
            widget.setProperty("agentHighlight", mode)
            if note:
                base = elem.original_tooltip or ""
                prefix = f"{base}\n" if base else ""
                agent_tag = tr_ui(_CTX, "highlighter.prefix_ai_agent", "[AI Agent]")
                widget.setToolTip(f"{prefix}{agent_tag} {note}")
            _repolish(widget)
            self._active_highlights.add(element_id)
        except RuntimeError:
            pass

    def _clear_single(self, elem: RegisteredUiElement) -> None:
        try:
            elem.widget.setProperty("agentHighlight", None)
            if elem.original_tooltip is not None:
                elem.widget.setToolTip(elem.original_tooltip)
            _repolish(elem.widget)
        except RuntimeError:
            pass
        self._active_highlights.discard(elem.element_id)

    def clear_highlights(self, element_ids: list[str] | None = None) -> dict[str, Any]:
        targets = list(self._active_highlights) if element_ids is None else list(element_ids)
        cleared: list[str] = []
        for eid in targets:
            elem = self._elements.get(eid)
            if elem is not None:
                self._clear_single(elem)
                cleared.append(eid)
        return {"applied": True, "cleared": cleared}


def register_workbench_elements(highlighter: AgentUiHighlighter, window: Any) -> None:
    """Register key interactive controls across all Scientific RAW GUI sections."""

    def _reg(
        obj: Any, attr: str, eid: str, section_key: str, label: str, kind: str = "control"
    ) -> None:
        widget = getattr(obj, attr, None)
        highlighter.register_widget(eid, widget, section_key=section_key, label=label, kind=kind)

    sec = getattr(window, "input_section", None)
    if sec is not None:
        _reg(
            sec,
            "raw_edit",
            "input.raw_edit",
            "input",
            tr_ui(_CTX, "highlighter.input.raw_edit", "RAW path"),
            "edit",
        )
        _reg(
            sec,
            "raw_btn",
            "input.raw_btn",
            "input",
            tr_ui(_CTX, "highlighter.input.raw_btn", "Load RAW"),
            "button",
        )
        _reg(
            sec,
            "manifest_edit",
            "input.manifest_edit",
            "input",
            tr_ui(_CTX, "highlighter.input.manifest_edit", "CAL manifest path"),
            "edit",
        )
        _reg(
            sec,
            "manifest_btn",
            "input.manifest_btn",
            "input",
            tr_ui(_CTX, "highlighter.input.manifest_btn", "Load CAL manifest"),
            "button",
        )
        _reg(
            sec,
            "dcp_edit",
            "input.dcp_edit",
            "input",
            tr_ui(_CTX, "highlighter.input.dcp_edit", "DCP profile path"),
            "edit",
        )
        _reg(
            sec,
            "dcp_btn",
            "input.dcp_btn",
            "input",
            tr_ui(_CTX, "highlighter.input.dcp_btn", "Load DCP profile"),
            "button",
        )
        _reg(
            sec,
            "mode_combo",
            "input.mode_combo",
            "input",
            tr_ui(_CTX, "highlighter.input.mode_combo", "Execution mode"),
            "combo",
        )
        _reg(
            sec,
            "catalog_update",
            "input.catalog_update",
            "input",
            tr_ui(_CTX, "highlighter.input.catalog_update", "Update camera data"),
            "button",
        )
        _reg(
            sec,
            "catalog_offline",
            "input.catalog_offline",
            "input",
            tr_ui(_CTX, "highlighter.input.catalog_offline", "Offline camera data"),
            "button",
        )
        _reg(
            sec,
            "catalog_status",
            "input.catalog_status",
            "input",
            tr_ui(_CTX, "highlighter.input.catalog_status", "Camera data status"),
            "edit",
        )
        _reg(
            sec,
            "info_label",
            "input.info_label",
            "input",
            tr_ui(_CTX, "highlighter.input.info_label", "Calibration summary"),
            "label",
        )

    sec = getattr(window, "color_section", None)
    if sec is not None:
        _reg(
            sec,
            "color_source_combo",
            "input.color_source_combo",
            "color_wb",
            tr_ui(_CTX, "highlighter.input.color_source_combo", "Color source"),
            "combo",
        )
        _reg(
            sec,
            "wb_combo",
            "color_wb.wb_combo",
            "color_wb",
            tr_ui(_CTX, "highlighter.color_wb.wb_combo", "WB source"),
            "combo",
        )
        _reg(
            sec,
            "hsm_check",
            "color_wb.hsm_check",
            "color_wb",
            tr_ui(_CTX, "highlighter.color_wb.hsm_check", "Apply HueSatMap"),
            "checkbox",
        )
        _reg(
            sec,
            "look_check",
            "color_wb.look_check",
            "color_wb",
            tr_ui(_CTX, "highlighter.color_wb.look_check", "Apply LookTable"),
            "checkbox",
        )
        _reg(
            sec,
            "baseline_check",
            "color_wb.baseline_check",
            "color_wb",
            tr_ui(_CTX, "highlighter.color_wb.baseline_check", "Apply BaselineExposure"),
            "checkbox",
        )
        ft = getattr(sec, "fine_tuning", None)
        if ft is not None:
            _reg(
                ft,
                "action_button",
                "color_wb.fine_tuning_btn",
                "color_wb",
                tr_ui(_CTX, "highlighter.color_wb.fine_tuning_btn", "Estimate/Apply WB"),
                "button",
            )
            _reg(
                ft,
                "reset_button",
                "color_wb.reset_btn",
                "color_wb",
                tr_ui(_CTX, "highlighter.color_wb.reset_btn", "Reset WB"),
                "button",
            )

    sec = getattr(window, "tone_section", None)
    if sec is not None:
        _reg(
            sec,
            "ev_spin",
            "tone.ev_spin",
            "tone",
            tr_ui(_CTX, "highlighter.tone.ev_spin", "Exposure (EV)"),
            "spin",
        )
        _reg(
            sec,
            "tone_source_combo",
            "tone.tone_source_combo",
            "tone",
            tr_ui(_CTX, "highlighter.tone.tone_source_combo", "Tone source"),
            "combo",
        )
        ft = getattr(sec, "fine_tuning", None)
        if ft is not None:
            _reg(
                ft,
                "action_button",
                "tone.fine_tuning_btn",
                "tone",
                tr_ui(_CTX, "highlighter.tone.fine_tuning_btn", "Estimate/Apply Tone"),
                "button",
            )
            _reg(
                ft,
                "reset_button",
                "tone.reset_btn",
                "tone",
                tr_ui(_CTX, "highlighter.tone.reset_btn", "Reset Tone"),
                "button",
            )

    sec = getattr(window, "demosaic_section", None)
    if sec is not None:
        _reg(
            sec,
            "algo_combo",
            "demosaicing.algo_combo",
            "demosaicing",
            tr_ui(_CTX, "highlighter.demosaicing.algo_combo", "Demosaicing algorithm"),
            "combo",
        )

    sec = getattr(window, "optics_section", None)
    if sec is not None:
        _reg(
            sec,
            "lca_mode",
            "optics.lca_mode",
            "optics",
            tr_ui(_CTX, "highlighter.optics.lca_mode", "Chromatic aberration"),
            "combo",
        )
        _reg(
            sec.lca,
            "action",
            "optics.aberration_apply",
            "optics",
            tr_ui(_CTX, "highlighter.optics.aberration_apply", "Estimate or apply aberration"),
            "button",
        )
        _reg(
            sec,
            "distortion_action",
            "optics.distortion_apply",
            "optics",
            tr_ui(_CTX, "highlighter.optics.distortion_apply", "Apply distortion"),
            "button",
        )
        _reg(
            sec.lca,
            "analyze",
            "optics.lca_analyze",
            "optics",
            tr_ui(_CTX, "highlighter.optics.lca_analyze", "Analyze LCA values"),
            "button",
        )
        _reg(
            sec.lens_manual,
            "copy_cal",
            "optics.manual_copy_cal",
            "optics",
            tr_ui(_CTX, "highlighter.optics.manual_copy_cal", "Copy lens from the .cal"),
            "button",
        )
        _reg(
            sec,
            "distortion_source",
            "optics.distortion_source",
            "optics",
            tr_ui(_CTX, "highlighter.optics.distortion_source", "Distortion source"),
            "combo",
        )

    sec = getattr(window, "noise_section", None)
    if sec is not None:
        _reg(
            sec,
            "denoise_radius",
            "noise.denoise_radius",
            "noise",
            tr_ui(_CTX, "highlighter.noise.denoise_radius", "Noise radius"),
            "spin",
        )
        _reg(
            sec,
            "denoise_strength",
            "noise.denoise_strength",
            "noise",
            tr_ui(_CTX, "highlighter.noise.denoise_strength", "Noise strength"),
            "spin",
        )
        _reg(
            sec,
            "source",
            "noise.source",
            "noise",
            tr_ui(_CTX, "highlighter.noise.source", "Noise source"),
            "combo",
        )
        _reg(
            sec,
            "selectivity",
            "noise.selectivity",
            "noise",
            tr_ui(_CTX, "highlighter.noise.selectivity", "Noise selectivity"),
            "spin",
        )
        _reg(
            sec,
            "patch_size",
            "noise.patch_size",
            "noise",
            tr_ui(_CTX, "highlighter.noise.patch_size", "Noise patch size"),
            "spin",
        )
        _reg(
            sec,
            "signal_min",
            "noise.signal_min",
            "noise",
            tr_ui(_CTX, "highlighter.noise.signal_min", "Minimum signal"),
            "spin",
        )
        _reg(
            sec,
            "signal_max",
            "noise.signal_max",
            "noise",
            tr_ui(_CTX, "highlighter.noise.signal_max", "Maximum signal"),
            "spin",
        )
        _reg(
            sec,
            "evaluate_button",
            "noise.evaluate_button",
            "noise",
            tr_ui(_CTX, "highlighter.noise.evaluate_button", "Evaluate noise"),
            "button",
        )
        sigma_labels = {
            "R": tr_ui(_CTX, "highlighter.noise.sigma_r", "Sigma R"),
            "G1": tr_ui(_CTX, "highlighter.noise.sigma_g1", "Sigma G1"),
            "G2": tr_ui(_CTX, "highlighter.noise.sigma_g2", "Sigma G2"),
            "B": tr_ui(_CTX, "highlighter.noise.sigma_b", "Sigma B"),
        }
        for phase, spin in sec.sigmas.items():
            eid = f"noise.sigma_{phase.lower()}"
            highlighter.register_widget(
                eid,
                spin,
                section_key="noise",
                label=sigma_labels.get(phase, f"Sigma {phase}"),
                kind="spin",
            )

    sec = getattr(window, "framing_section", None)
    if sec is not None:
        _reg(
            sec,
            "rotate_left",
            "framing.rotate_left",
            "framing",
            tr_ui(_CTX, "highlighter.framing.rotate_left", "Rotate left"),
            "button",
        )
        _reg(
            sec,
            "rotate_right",
            "framing.rotate_right",
            "framing",
            tr_ui(_CTX, "highlighter.framing.rotate_right", "Rotate right"),
            "button",
        )
        _reg(
            sec,
            "edit_crop",
            "framing.edit_crop",
            "framing",
            tr_ui(_CTX, "highlighter.framing.edit_crop", "Edit crop"),
            "button",
        )
        _reg(
            sec,
            "aspect_combo",
            "framing.aspect_combo",
            "framing",
            tr_ui(_CTX, "highlighter.framing.aspect_combo", "Crop aspect ratio"),
            "combo",
        )
        _reg(
            sec,
            "swap_button",
            "framing.swap",
            "framing",
            tr_ui(_CTX, "highlighter.framing.swap", "Swap crop width and height"),
            "button",
        )
        _reg(
            sec,
            "remove_button",
            "framing.remove_crop",
            "framing",
            tr_ui(_CTX, "highlighter.framing.remove_crop", "Remove crop"),
            "button",
        )

    sec = getattr(window, "precision_section", None)
    if sec is not None:
        _reg(
            sec,
            "precision_combo",
            "precision.precision_combo",
            "precision",
            tr_ui(_CTX, "highlighter.precision.precision_combo", "Numeric precision"),
            "combo",
        )

    sec = getattr(window, "export_section", None)
    if sec is not None:
        _reg(
            sec,
            "format_combo",
            "export.format_combo",
            "export",
            tr_ui(_CTX, "highlighter.export.format_combo", "Output format"),
            "combo",
        )
        _reg(
            sec,
            "cs_combo",
            "export.cs_combo",
            "export",
            tr_ui(_CTX, "highlighter.export.cs_combo", "Color space"),
            "combo",
        )
        _reg(
            sec,
            "encoding_combo",
            "export.encoding_combo",
            "export",
            tr_ui(_CTX, "highlighter.export.encoding_combo", "Bit depth"),
            "combo",
        )
        _reg(
            sec,
            "quality_spin",
            "export.quality_spin",
            "export",
            tr_ui(_CTX, "highlighter.export.quality_spin", "JPEG quality"),
            "spin",
        )
        _reg(
            sec,
            "export_btn",
            "export.export_btn",
            "export",
            tr_ui(_CTX, "highlighter.export.export_btn", "Develop and export"),
            "button",
        )
        _reg(
            sec,
            "batch_btn",
            "export.batch_btn",
            "export",
            tr_ui(_CTX, "highlighter.export.batch_btn", "Batch process"),
            "button",
        )

    sec = getattr(window, "sharpness_section", None)
    if sec is not None:
        _reg(
            sec,
            "amount",
            "sharpen.amount",
            "sharpness",
            tr_ui(_CTX, "highlighter.sharpen.amount", "Sharpening amount"),
            "spin",
        )
        _reg(
            sec,
            "radius",
            "sharpen.radius",
            "sharpness",
            tr_ui(_CTX, "highlighter.sharpen.radius", "Sharpening radius"),
            "spin",
        )
        _reg(
            sec,
            "noise_threshold",
            "sharpen.noise_threshold",
            "sharpness",
            tr_ui(_CTX, "highlighter.sharpen.noise_threshold", "Sharpening noise threshold"),
            "spin",
        )
        _reg(
            sec,
            "halo_limit",
            "sharpen.halo_limit",
            "sharpness",
            tr_ui(_CTX, "highlighter.sharpen.halo_limit", "Sharpening halo limit"),
            "spin",
        )
        _reg(
            sec,
            "loupe_button",
            "sharpen.loupe_button",
            "sharpness",
            tr_ui(_CTX, "highlighter.sharpen.loupe_button", "Sharpness loupe"),
            "button",
        )

    tab = getattr(window, "detail_tab", None)
    if tab is not None:
        _reg(
            tab,
            "stage_combo",
            "detail.stage_combo",
            "detail",
            tr_ui(_CTX, "highlighter.detail.stage_combo", "Detail analysis stage"),
            "combo",
        )
        _reg(
            tab,
            "window_combo",
            "detail.window_combo",
            "detail",
            tr_ui(_CTX, "highlighter.detail.window_combo", "Detail window size"),
            "combo",
        )
        _reg(
            tab,
            "map_combo",
            "detail.map_combo",
            "detail",
            tr_ui(_CTX, "highlighter.detail.map_combo", "Detail map"),
            "combo",
        )
        _reg(
            tab,
            "analyze_btn",
            "detail.analyze_btn",
            "detail",
            tr_ui(_CTX, "highlighter.detail.analyze_btn", "Analyze detail"),
            "button",
        )
        _reg(
            tab,
            "cancel_btn",
            "detail.cancel_btn",
            "detail",
            tr_ui(_CTX, "highlighter.detail.cancel_btn", "Cancel detail analysis"),
            "button",
        )
        _reg(
            tab,
            "export_btn",
            "detail.export_btn",
            "detail",
            tr_ui(_CTX, "highlighter.detail.export_btn", "Export detail analysis"),
            "button",
        )

    dialog = getattr(window, "_task_dialog", None)
    if dialog is not None:
        _reg(
            dialog,
            "cancel_button",
            "task_dialog.cancel",
            "export",
            tr_ui(_CTX, "highlighter.task.cancel", "Cancel running task"),
            "button",
        )

    cc = getattr(window, "chart_controls", None)
    if cc is not None:
        _reg(
            cc,
            "hfp_button",
            "chart.hfp_button",
            "chart",
            tr_ui(_CTX, "highlighter.chart.hfp_button", "High-Fidelity Preview"),
            "button",
        )
        _reg(
            cc,
            "chart_combo",
            "chart.chart_combo",
            "chart",
            tr_ui(_CTX, "highlighter.chart.chart_combo", "Chart selector"),
            "combo",
        )
        _reg(
            cc,
            "place_button",
            "chart.place_button",
            "chart",
            tr_ui(_CTX, "highlighter.chart.place_button", "Place chart"),
            "button",
        )
        _reg(
            cc,
            "orientation_combo",
            "chart.orientation_combo",
            "chart",
            tr_ui(_CTX, "highlighter.chart.orientation_combo", "Chart orientation"),
            "combo",
        )
        _reg(
            cc,
            "auto_button",
            "chart.auto_button",
            "chart",
            tr_ui(_CTX, "highlighter.chart.auto_button", "Auto-detect"),
            "button",
        )
        _reg(
            cc,
            "measure_button",
            "chart.measure_button",
            "chart",
            tr_ui(_CTX, "highlighter.chart.measure_button", "Measure CFA"),
            "button",
        )
        _reg(
            cc,
            "cgats_button",
            "chart.cgats_button",
            "chart",
            tr_ui(_CTX, "highlighter.chart.cgats_button", "Select CGATS"),
            "button",
        )
        _reg(
            cc,
            "reset_button",
            "chart.reset_button",
            "chart",
            tr_ui(_CTX, "highlighter.chart.reset_button", "Use CAL"),
            "button",
        )
        _reg(
            cc,
            "visibility_button",
            "chart.visibility_button",
            "chart",
            tr_ui(_CTX, "highlighter.chart.visibility_button", "Show or hide chart"),
            "button",
        )
