"""Agent controller: window tabs, console and highlights."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Literal

from scientific_raw.mcp.exceptions import (
    McpParameterError,
    McpPreconditionError,
)

if TYPE_CHECKING:
    pass
from scientific_raw.mcp.controller_attributes import ControllerAttributes


class ViewTools(ControllerAttributes):
    """Agent controller: window tabs, console and highlights."""

    def select_gui_tab(
        self,
        *,
        preview_tab: Literal[
            "preview", "hfp", "measurements", "delta_e", "oecf", "wb", "lca", "noise", "detail"
        ]
        | None = None,
        accordion_section: str | None = None,
    ) -> dict[str, Any]:
        """Switch the active preview/analysis tab or expand an accordion section in the GUI."""
        win = self._window()
        if win is None:
            return self._envelope(
                action="select_gui_tab",
                stage="ui",
                summary="No active GUI window (headless mode).",
                data={"applied": False},
            )
        tab_map = {
            "preview": 0,
            "hfp": win.preview_tabs.indexOf(win.hfp_tab),
            "measurements": win.preview_tabs.indexOf(win.measurements_table),
            "delta_e": win.preview_tabs.indexOf(win.delta_tab),
            "oecf": win.preview_tabs.indexOf(win.oecf_tab),
            "wb": win.preview_tabs.indexOf(win.wb_tab),
            "lca": win.preview_tabs.indexOf(win.lca_tab),
            "noise": win.preview_tabs.indexOf(win.noise_tab),
            "detail": win.preview_tabs.indexOf(win.detail_tab),
        }
        if preview_tab is not None:
            if preview_tab not in tab_map:
                raise McpParameterError(
                    "Invalid preview tab.",
                    stage="ui",
                    parameter="preview_tab",
                    allowed=list(tab_map),
                )
            if tab_map[preview_tab] < 0:
                raise McpPreconditionError(
                    "The HFP tab has not been built yet.", stage="ui", missing_prerequisite="hfp"
                )
            win.preview_tabs.setCurrentIndex(tab_map[preview_tab])
        if accordion_section is not None and hasattr(win, "agent_highlighter"):
            win.agent_highlighter.focus_section(accordion_section, force=True)
        return self._envelope(
            action="select_gui_tab",
            stage="ui",
            summary="GUI view updated.",
            data={
                "applied": True,
                "preview_tab": preview_tab,
                "accordion_section": accordion_section,
            },
        )

    def get_console_logs(self, *, max_lines: int = 80) -> dict[str, Any]:
        """Return recent scientific console logs and warnings."""
        win = self._window()
        if win is not None:
            logs = win.log_view.toPlainText().splitlines()[-max_lines:]
            warnings = win.warnings_view.toPlainText().splitlines()[-max_lines:]
        else:
            logs = list(getattr(self.session, "logs", ()))[-max_lines:]
            warnings = list(getattr(self.session, "warnings", ()))[-max_lines:]
        return self._envelope(
            action="get_console_logs",
            stage="ui",
            summary=f"{len(logs)} log lines and {len(warnings)} warnings.",
            data={"logs": logs, "warnings": warnings},
        )

    def list_ui_elements(self, *, section_key: str | None = None) -> dict[str, Any]:
        """Return registered semantic GUI element IDs for agent highlighting."""
        elements: list[dict[str, str]] = []
        if self._ui_list_elements_callback is not None:
            elements = self._ui_list_elements_callback(section_key)
        return {
            "count": len(elements),
            "section_key": section_key,
            "elements": elements,
        }

    def highlight_ui_elements(
        self,
        *,
        element_ids: list[str],
        mode: str = "review",
        section_key: str | None = None,
        note: str | None = None,
        clear_previous: bool = False,
        pulse: bool = True,
    ) -> dict[str, Any]:
        """Highlight specific GUI widgets to guide the user."""
        if self._ui_highlight_callback is None:
            return self._envelope(
                action="highlight_ui_elements",
                stage="ui",
                summary="No active GUI highlighter.",
                data={"applied": False, "reason": "no_gui"},
            )
        if mode == "clear":
            res = self._ui_highlight_callback(
                {"action": "clear", "element_ids": element_ids or None}
            )
        else:
            res = self._ui_highlight_callback(
                {
                    "action": "highlight",
                    "element_ids": list(element_ids),
                    "mode": mode,
                    "section_key": section_key,
                    "note": note,
                    "clear_previous": clear_previous,
                    "pulse": pulse,
                }
            )
        return self._envelope(
            action="highlight_ui_elements",
            stage="ui",
            summary=f"GUI highlight applied ({mode}): {len(res.get('highlighted', []))} controls.",
            data=res,
        )

    def clear_ui_highlights(self, *, element_ids: list[str] | None = None) -> dict[str, Any]:
        """Clear agent highlights in the GUI."""
        if self._ui_highlight_callback is None:
            return self._envelope(
                action="clear_ui_highlights",
                stage="ui",
                summary="No active GUI highlighter.",
                data={"applied": False},
            )
        res = self._ui_highlight_callback({"action": "clear", "element_ids": element_ids})
        return self._envelope(
            action="clear_ui_highlights",
            stage="ui",
            summary="Agent highlights cleared.",
            data=res,
        )
