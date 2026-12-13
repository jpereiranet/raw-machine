"""Export Scientific RAW MCP capability manifest with canonical ui_catalog."""

from __future__ import annotations

import json
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import Any

from scientific_raw.gui.agent_highlighter import TOOL_TO_UI_TARGET
from scientific_raw.i18n.catalog import build_ui_catalog
from scientific_raw.mcp.controller import ScientificRawAgentController
from scientific_raw.mcp.server import build_default_registry


def _resolve_app_version() -> str:
    try:
        raw_ver = version("scientific-raw")
    except PackageNotFoundError:
        return "0.1.0"
    if ".dev" in raw_ver:
        base, _, dev = raw_ver.partition(".dev")
        return f"{base}-dev{dev}"
    return raw_ver


def build_capability_manifest(*, include_ui_catalog: bool = True) -> dict[str, Any]:
    """Build the full Scientific RAW capability manifest dict."""
    ctrl = ScientificRawAgentController()
    registry = build_default_registry(ctrl)
    ui_catalog = (
        build_ui_catalog(tool_targets=TOOL_TO_UI_TARGET) if include_ui_catalog else None
    )
    return registry.export_capability_manifest(
        app_id="scientific_raw",
        app_version=_resolve_app_version(),
        tool_targets=TOOL_TO_UI_TARGET,
        ui_catalog=ui_catalog,
    )


def export_manifest(
    output_path: Path | None = None,
    *,
    include_ui_catalog: bool = True,
) -> dict[str, Any]:
    """Generate the capability manifest and optionally write it as UTF-8 JSON."""
    manifest = build_capability_manifest(include_ui_catalog=include_ui_catalog)
    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(
            json.dumps(manifest, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
    return manifest
