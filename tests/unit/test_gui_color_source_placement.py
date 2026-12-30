"""The color source selector lives in section 2; camera data is the DB row of section 1."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace

import pytest
from PySide6.QtWidgets import QApplication, QFormLayout

from scientific_raw import scratch
from scientific_raw.catalog import client as catalog_client
from scientific_raw.gui.agent_highlighter import AgentUiHighlighter, register_workbench_elements
from scientific_raw.gui.main_window import ScientificRawMainWindow


@pytest.fixture
def app() -> QApplication:
    return QApplication.instance() or QApplication([])


@pytest.fixture
def window(app: QApplication, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Iterator:
    monkeypatch.setattr(scratch, "configured_directory", lambda: tmp_path)
    win = ScientificRawMainWindow(start_mcp=False)
    try:
        yield win
    finally:
        active = win.state.tasks.snapshot()["active"]
        if active is not None:
            win.state.tasks.finish(active["id"])
        win.close()


def test_selector_is_the_first_row_of_color_section(window) -> None:
    combo = window.color_section.color_source_combo
    assert window.color_section.layout().getWidgetPosition(combo)[0] == 0
    assert window.color_section.isAncestorOf(combo)
    assert window.input_section.isAncestorOf(window.input_section.catalog_update)
    assert not window.input_section.isAncestorOf(combo)


def test_selector_changes_the_source_and_follows_the_state(window) -> None:
    combo = window.color_section.color_source_combo
    combo.setCurrentIndex(combo.findData("cal"))
    assert window.state.params.color_source == "cal"

    window.state.params.color_source = "auto"
    window.state.notify_params_changed(refresh_preview=False)
    assert combo.currentData() == "auto"


def test_loaded_profile_enables_its_source(window, tmp_path: Path) -> None:
    combo = window.color_section.color_source_combo
    dcp = combo.model().item(combo.findData("dcp"))
    assert not dcp.isEnabled()

    window.state.profile_path = tmp_path / "profile.dcp"
    window.input_section.color_availability_changed.emit()
    assert dcp.isEnabled()


def test_highlighter_opens_the_color_section(window) -> None:
    highlighter = AgentUiHighlighter()
    register_workbench_elements(highlighter, window)
    sections = {e["element_id"]: e["section_key"] for e in highlighter.list_elements()}
    assert sections["input.color_source_combo"] == "color_wb"
    assert sections["input.catalog_update"] == "input"


def test_camera_data_is_a_row_between_dcp_and_mode(window) -> None:
    section = window.input_section
    layout = section.layout()
    rows = [
        layout.getWidgetPosition(widget)[0]
        for widget in (section.db_lbl, section.catalog_error_label, section.mode_combo)
    ]
    assert rows == sorted(rows)
    assert layout.itemAt(rows[0], QFormLayout.ItemRole.LabelRole).widget() is section.db_lbl
    assert section.catalog_status.isReadOnly()
    assert section.catalog_status.text() == ""
    assert section.catalog_status.placeholderText() == "Load a RAW file first"


def test_row_shows_the_download_date_and_any_failure(
    window, monkeypatch: pytest.MonkeyPatch
) -> None:
    section = window.input_section
    downloaded = {"cached": True, "downloaded_at": "2026-01-02T03:04:05Z"}
    monkeypatch.setattr(catalog_client, "camera_status", lambda *_: downloaded)
    window.state.inspection = SimpleNamespace(camera_make="Make", camera_model="Model")

    section.refresh_catalog_status()
    assert section.catalog_status.text() == "Downloaded on 2026-01-02"
    assert section.catalog_error_label.isHidden()

    section._catalog_error = "CATALOG_TIMEOUT"
    section.refresh_catalog_status()
    assert "CATALOG_TIMEOUT" in section.catalog_error_label.text()
    assert not section.catalog_error_label.isHidden()

    monkeypatch.setattr(
        catalog_client, "camera_status", lambda *_: {"cached": False, "downloaded_at": None}
    )
    section._reset_catalog_status()
    assert section.catalog_status.text() == ""
    assert section.catalog_status.placeholderText() == "Not downloaded yet"
    assert section.catalog_error_label.isHidden()
    window.state.inspection = None
