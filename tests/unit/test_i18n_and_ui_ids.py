"""Tests for canonical UI i18n, live language switching, and MCP ui_catalog parity."""

from __future__ import annotations

import os

import pytest
from PySide6.QtWidgets import QApplication

from scientific_raw.gui.main_window import ScientificRawMainWindow
from scientific_raw.i18n import TranslationManager
from scientific_raw.i18n.build import main as i18n_build_main
from scientific_raw.i18n.catalog import (
    DEFAULT_GUI_ROOT,
    extract_ui_entries,
    validate_extracted_entries,
)
from scientific_raw.mcp.manifest_exporter import build_capability_manifest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def test_ast_extraction_and_validation_clean() -> None:
    entries, scan_errors = extract_ui_entries(DEFAULT_GUI_ROOT)
    assert scan_errors == []
    assert len(entries) >= 500
    assert validate_extracted_entries(entries) == []


def test_i18n_build_check_passes() -> None:
    assert i18n_build_main(["--check"]) == 0


def test_live_language_switch_en_es_preserves_item_data() -> None:
    app = QApplication.instance()
    if not isinstance(app, QApplication):
        app = QApplication([])

    tm = TranslationManager()
    tm.apply_language("en", app, persist=False, require_qm=False)
    win = ScientificRawMainWindow()
    try:
        assert win.windowTitle() == "Scientific RAW — Workbench"
        assert win.view_menu.title() == "View"
        assert win.preview_tabs.tabText(1) == "Measurements"
        assert (
            win._accordion_sections["input"].toggle_btn.text().strip()
            == "1. Input & Calibration"
        )

        wb_data_before = [
            win.color_section.wb_combo.itemData(i)
            for i in range(win.color_section.wb_combo.count())
        ]
        tone_data_before = [
            win.tone_section.tone_source_combo.itemData(i)
            for i in range(win.tone_section.tone_source_combo.count())
        ]

        tm.apply_language("es", app, persist=False, require_qm=True)
        app.processEvents()

        assert win.view_menu.title() == "Vista"
        assert win.preview_tabs.tabText(1) == "Mediciones"
        assert (
            win._accordion_sections["input"].toggle_btn.text().strip()
            == "1. Entrada y Calibración"
        )
        assert [
            win.color_section.wb_combo.itemData(i)
            for i in range(win.color_section.wb_combo.count())
        ] == wb_data_before
        assert [
            win.tone_section.tone_source_combo.itemData(i)
            for i in range(win.tone_section.tone_source_combo.count())
        ] == tone_data_before

        tm.apply_language("en", app, persist=False, require_qm=False)
        app.processEvents()
        assert win.view_menu.title() == "View"
        assert win.preview_tabs.tabText(1) == "Measurements"
    finally:
        tm.apply_language("en", app, persist=False, require_qm=False)
        win.close()


@pytest.mark.parametrize("lang", ["en", "es"])
def test_manifest_includes_valid_ui_catalog_and_tool_links(lang: str) -> None:
    manifest = build_capability_manifest(include_ui_catalog=True)
    catalog = manifest["ui_catalog"]
    assert catalog["default_lang"] == "en"
    assert catalog["supported_langs"] == ["en", "es"]
    known_ids = {elem["ui_id"] for elem in catalog["elements"]}
    assert known_ids
    for elem in catalog["elements"]:
        assert elem["label_en"]
        assert lang == "en" or elem["translations"].get("es")
    for tool in manifest["tools"]:
        for uid in tool.get("ui_element_ids", []):
            assert uid in known_ids
