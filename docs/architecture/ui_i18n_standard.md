# Scientific RAW — UI i18n, Canonical `ui_id`, and MCP Contract Standard

This repository implements the cross-application **Metron CSK v2 UI i18n & Contract Standard** using PySide6 Qt Linguist (`.ts` / `.qm`) and deterministic AST extraction.

## Core Principles

1. **Canonical English (`en`) in code:** All user-facing strings under `src/scientific_raw/gui/` are written in canonical English using `tr_ui(context, ui_id, en_text, **kwargs)`.
2. **Literal arguments for AST extraction:** `tr_ui(...)` must receive string literal constants for `ui_id` and `en_text` (`context` may be a module-level `_CTX = "..."` constant). Never wrap `tr_ui` in a helper or pass variables/loops for `ui_id`/`en_text`.
3. **Unambiguous `ui_id` & `bind_ui_id`:** Every visible control, action, tab, dialog, status message, and tooltip has a unique dotted `ui_id` (e.g., `input.raw_btn`, `color_wb.fine_tuning_btn`, `menu.view.language`). Widgets and `QAction`s are tagged with `bind_ui_id(widget, ui_id)`. Internal values, enums, and combo payload keys live in `Qt.ItemDataRole.UserRole` (`itemData`) and are never translated.
4. **English is the default everywhere:** any text that has no translation, for whatever reason (exception messages, core warnings, CLI errors, MCP descriptions, summaries and resources, logs), is written in English. Spanish exists only in the `.ts` catalog. When the window has to show in the interface language a text produced outside `gui/`, it rebuilds it in `gui/agent_texts.py` from the data (task name, advice severity and figures) so that the core never imports Qt. `tests/unit/test_english_default_texts.py` flags Spanish literals in the package (heuristic).
5. **Live language switching:** `View -> Language` (`English` / `Español`) and `--lang en|es` call `TranslationManager.apply_language(...)`, which installs/removes `QTranslator` and triggers `QEvent.Type.LanguageChange` so `retranslate_ui()` updates widgets in place.
6. **Derived Spanish (`es`) catalog & binary `.qm`:**
   - Source catalog: `resources/i18n/scientific_raw_es.ts`
   - Compiled binary: `src/scientific_raw/resources/i18n/scientific_raw_es.qm`
   - Verification command: `python -m scientific_raw.i18n.build --check` (must exit `0`, zero unfinished/stale entries).
6. **MCP capability manifest & Metron CSK v2 parity:**
   - `scientific_raw.mcp.manifest_exporter.export_manifest` exports `ui_catalog` (all canonical `ui_id`s, `label_en`, `translations`, and linked `mcp_tools`) and `tools[*].ui_element_ids` (from `TOOL_TO_UI_TARGET`).
   - CLI command: `scientific-raw mcp manifest --output <path>`.

## Maintenance Checklist for Future Changes

Whenever you add or modify GUI controls, labels, tabs, dialogs, or MCP tools:

1. Use `tr_ui(_CTX, "<stage>.<element>", "<Canonical English>")` with literal `ui_id` and `en_text`.
2. Preserve all `{placeholder}` names, physical units (`EV`, `px`, `dB`, `ΔE00`, `L*`, `a*`, `b*`), and domain tokens (`CFA`, `DCP`, `CAL`, `CGATS`, `OECF`, `LCA`, `WB`, `HFP`, `PCHIP`, `MCP`).
3. Update `retranslate_ui()` on the owning widget/window so live switching updates the new label/control cleanly.
4. Add/update the Spanish `<translation>` in `resources/i18n/scientific_raw_es.ts` and run:
   - `F:\anaconda3\envs\raw-machine\python.exe -m scientific_raw.i18n.build`
   - `F:\anaconda3\envs\raw-machine\python.exe -m scientific_raw.i18n.build --check`
5. If adding/renaming MCP tools or highlighted widgets, update `TOOL_TO_UI_TARGET` in `src/scientific_raw/gui/agent_highlighter.py` and re-verify `scientific-raw mcp manifest`.
6. Run `pytest`, `ruff check`, `ruff format --check`, and `python tools/mypy_gate.py`.
