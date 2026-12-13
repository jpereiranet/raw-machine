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
    "render_high_fidelity_preview": ("chart", "chart.hfp_button"),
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
        self._active_animations: dict[str, tuple[QPropertyAnimation, QGraphicsDropShadowEffect]] = {}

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
            self._set_element_highlight(element_id, "active", note=f"Ejecutando {tool_name}")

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
                widget.setToolTip(f"{prefix}[Agente IA] {note}")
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

    def _reg(obj: Any, attr: str, eid: str, section_key: str, label: str, kind: str = "control") -> None:
        widget = getattr(obj, attr, None)
        highlighter.register_widget(eid, widget, section_key=section_key, label=label, kind=kind)

    sec = getattr(window, "input_section", None)
    if sec is not None:
        _reg(sec, "raw_edit", "input.raw_edit", "input", "Ruta RAW", "edit")
        _reg(sec, "raw_btn", "input.raw_btn", "input", "Cargar RAW", "button")
        _reg(sec, "manifest_edit", "input.manifest_edit", "input", "Ruta manifiesto CAL", "edit")
        _reg(sec, "manifest_btn", "input.manifest_btn", "input", "Cargar manifiesto CAL", "button")
        _reg(sec, "dcp_edit", "input.dcp_edit", "input", "Ruta perfil DCP", "edit")
        _reg(sec, "dcp_btn", "input.dcp_btn", "input", "Cargar perfil DCP", "button")
        _reg(sec, "mode_combo", "input.mode_combo", "input", "Modo de ejecución", "combo")
        _reg(sec, "info_label", "input.info_label", "input", "Resumen de calibración", "label")

    sec = getattr(window, "color_section", None)
    if sec is not None:
        _reg(sec, "wb_combo", "color_wb.wb_combo", "color_wb", "Origen WB", "combo")
        _reg(sec, "hsm_check", "color_wb.hsm_check", "color_wb", "Aplicar HueSatMap", "checkbox")
        _reg(sec, "look_check", "color_wb.look_check", "color_wb", "Aplicar LookTable", "checkbox")
        _reg(sec, "tone_check", "color_wb.tone_check", "color_wb", "Aplicar ToneCurve DCP", "checkbox")
        ft = getattr(sec, "fine_tuning", None)
        if ft is not None:
            _reg(ft, "action_button", "color_wb.fine_tuning_btn", "color_wb", "Estimar/Aplicar WB", "button")
            _reg(ft, "reset_button", "color_wb.reset_btn", "color_wb", "Reset WB", "button")

    sec = getattr(window, "tone_section", None)
    if sec is not None:
        _reg(sec, "ev_spin", "tone.ev_spin", "tone", "Exposición (EV)", "spin")
        _reg(sec, "ev_auth_check", "tone.ev_auth_check", "tone", "Autorizar ganancia export", "checkbox")
        _reg(sec, "tone_model_combo", "tone.tone_model_combo", "tone", "Modelo tonal", "combo")
        ft = getattr(sec, "fine_tuning", None)
        if ft is not None:
            _reg(ft, "action_button", "tone.fine_tuning_btn", "tone", "Estimar/Aplicar Tonal", "button")
            _reg(ft, "reset_button", "tone.reset_btn", "tone", "Reset Tonal", "button")

    sec = getattr(window, "demosaic_section", None)
    if sec is not None:
        _reg(sec, "algo_combo", "demosaicing.algo_combo", "demosaicing", "Algoritmo de demosaicing", "combo")

    sec = getattr(window, "optics_section", None)
    if sec is not None:
        _reg(sec, "lca_check", "optics.lca_check", "optics", "Corrección LCA Automatica", "button")

    sec = getattr(window, "noise_section", None)
    if sec is not None:
        _reg(sec, "denoise_check", "noise.denoise_check", "noise", "Reducción de ruido CFA", "checkbox")
        _reg(sec, "denoise_radius", "noise.denoise_radius", "noise", "Radio ruido", "spin")
        _reg(sec, "denoise_strength", "noise.denoise_strength", "noise", "Fuerza ruido", "spin")
        _reg(sec, "source", "noise.source", "noise", "Origen ruido", "combo")
        _reg(sec, "backend", "noise.backend", "noise", "Backend ruido", "combo")
        _reg(sec, "selectivity", "noise.selectivity", "noise", "Selectividad ruido", "spin")
        _reg(sec, "patch_size", "noise.patch_size", "noise", "Bloque ruido", "spin")
        _reg(sec, "signal_min", "noise.signal_min", "noise", "Señal mínima", "spin")
        _reg(sec, "signal_max", "noise.signal_max", "noise", "Señal máxima", "spin")
        _reg(sec, "evaluate_button", "noise.evaluate_button", "noise", "Evaluar ruido", "button")
        for phase, spin in sec.sigmas.items():
            highlighter.register_widget(f"noise.sigma_{phase.lower()}", spin, section_key="noise",
                                        label=f"Sigma {phase}", kind="spin")

    sec = getattr(window, "precision_section", None)
    if sec is not None:
        _reg(sec, "precision_combo", "precision.precision_combo", "precision", "Precisión numérica", "combo")

    sec = getattr(window, "export_section", None)
    if sec is not None:
        _reg(sec, "format_combo", "export.format_combo", "export", "Formato salida", "combo")
        _reg(sec, "cs_combo", "export.cs_combo", "export", "Espacio de color", "combo")
        _reg(sec, "encoding_combo", "export.encoding_combo", "export", "Profundidad bits", "combo")
        _reg(sec, "quality_spin", "export.quality_spin", "export", "Calidad JPEG", "spin")
        _reg(sec, "report_check", "export.report_check", "export", "Guardar informe JSON", "checkbox")
        _reg(sec, "export_btn", "export.export_btn", "export", "Revelar y exportar", "button")
        _reg(sec, "cancel_noise_btn", "export.cancel_noise_btn", "export", "Cancelar ruido", "button")

    cc = getattr(window, "chart_controls", None)
    if cc is not None:
        _reg(cc, "hfp_button", "chart.hfp_button", "chart", "High-Fidelity Preview", "button")
        _reg(cc, "chart_combo", "chart.chart_combo", "chart", "Selector de carta", "combo")
        _reg(cc, "place_button", "chart.place_button", "chart", "Situar carta", "button")
        _reg(cc, "auto_button", "chart.auto_button", "chart", "Detección automática", "button")
        _reg(cc, "measure_button", "chart.measure_button", "chart", "Medir CFA", "button")
        _reg(cc, "cgats_button", "chart.cgats_button", "chart", "Seleccionar CGATS", "button")
        _reg(cc, "reset_button", "chart.reset_button", "chart", "Usar CAL", "button")
        _reg(cc, "visibility_button", "chart.visibility_button", "chart", "Ocultar o mostrar carta", "button")
