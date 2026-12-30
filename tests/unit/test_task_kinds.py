"""MCP readers wait for a running task whatever language its name is shown in."""

from __future__ import annotations

from threading import Event, Thread

import pytest

from scientific_raw.execution.tasks import CHART_MEASURE, CHART_TONE, CHART_WB, PREVIEW
from scientific_raw.mcp.controller import ScientificRawAgentController
from scientific_raw.mcp.exceptions import ScientificRawMcpError
from scientific_raw.mcp.server import build_default_registry


@pytest.mark.parametrize(
    ("kind", "reader"),
    [
        (PREVIEW, "get_preview_data"),
        (CHART_MEASURE, "get_chart_measurements"),
        (CHART_MEASURE, "get_chart_analysis"),
        (CHART_WB, "get_chart_analysis"),
        (CHART_TONE, "get_chart_analysis"),
    ],
)
def test_reader_reports_busy_for_a_translated_task(kind: str, reader: str) -> None:
    controller = ScientificRawAgentController()
    registry = build_default_registry(controller)
    controller.session.tasks.begin("Any translated name", kind=kind)
    with pytest.raises(ScientificRawMcpError) as info:
        registry.call_tool(reader, {})
    assert info.value.mcp_code == "TASK_BUSY"


def test_headless_tool_tasks_carry_their_kind(monkeypatch: pytest.MonkeyPatch) -> None:
    controller = ScientificRawAgentController()
    registry = build_default_registry(controller)
    started, release = Event(), Event()

    def render() -> dict:
        started.set()
        assert release.wait(5)
        return {}

    monkeypatch.setattr(controller, "render_preview", render)
    thread = Thread(target=lambda: registry.call_tool("render_preview", {}))
    thread.start()
    try:
        assert started.wait(5)
        with pytest.raises(ScientificRawMcpError) as info:
            registry.call_tool("get_preview_data", {})
        assert info.value.mcp_code == "TASK_BUSY"
    finally:
        release.set()
        thread.join(5)
