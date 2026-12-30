"""Guided scientific MCP prompt templates for Scientific RAW AI agents."""

from __future__ import annotations

from typing import Any

from scientific_raw.mcp.controller import ScientificRawAgentController
from scientific_raw.mcp.registry import McpCapabilityRegistry, PromptArgument


def register_default_prompts(
    registry: McpCapabilityRegistry,
    controller: ScientificRawAgentController,
) -> None:
    """Register workflow prompts aligning connected LLMs with Scientific RAW rules."""

    def _render_develop_workflow(args: dict[str, Any]) -> list[dict[str, Any]]:
        output_path = str(args.get("output_path", "output_scientific.tif"))
        color_space = str(args.get("color_space", "xyz_d50"))
        demosaicing = str(args.get("demosaicing", "malvar2004"))
        text = (
            "Act as a scientific operator of Scientific RAW following these strict rules:\n"
            "1. Call `get_session_overview` to check the RAW, the JSON manifest / DCP and the mode "
            "(`strict` or `standard`).\n"
            "2. Do not switch silently between `strict` and `standard`, nor enable chart gain/WB/curve "
            "without explicit authorization from the user.\n"
            "3. Do not apply implicit clipping or balances: check `CalibrationResolution` with "
            "`validate_calibration`.\n"
            f"4. Set the parameters with `update_parameters` (e.g. `demosaicing='{demosaicing}'`, "
            f"`color_space='{color_space}'`, `target_dtype='float64'`).\n"
            f"5. Run `develop_and_export(output_path='{output_path}')` and report hashes, warnings "
            "and domains.\n"
            "6. If you query the Metron CSK knowledge base (`knowledge_*`), use its internal IDs "
            "(DOC-*, OPR-*, ALG-*, VAR-*, PAR-*, CAP-*) only internally and do not expose them "
            "unless auditing."
        )
        return [{"role": "user", "content": {"type": "text", "text": text}}]

    def _render_chart_diagnosis(_args: dict[str, Any]) -> list[dict[str, Any]]:
        overview = controller.get_session_overview()
        text = (
            "Analyze the current Scientific RAW session (RAW, calibration, preview and control chart). "
            "If a chart is placed, run or review `measure_chart_cfa`, assess ΔE00, OECF and white "
            "balance, and query Metron CSK (`knowledge_*`) if you need technical foundations without "
            "exposing internal IDs.\n\n"
            f"Current state:\n{overview['summary']}"
        )
        return [{"role": "user", "content": {"type": "text", "text": text}}]

    registry.register_prompt(
        name="scientific_raw_develop_workflow",
        description="Step by step guide to validate the calibration and develop a RAW reproducibly.",
        arguments=(
            PromptArgument(
                name="output_path",
                description="Output path for TIFF/JPEG.",
                required=False,
            ),
            PromptArgument(
                name="color_space",
                description="Color space ('xyz_d50', 'srgb', 'adobe_rgb', 'prophoto', etc.).",
                required=False,
            ),
            PromptArgument(
                name="demosaicing",
                description="Demosaicing algorithm ('malvar2004', 'menon2007', 'mlri', etc.).",
                required=False,
            ),
        ),
        renderer=_render_develop_workflow,
    )

    registry.register_prompt(
        name="diagnose_chart_and_profile",
        description="Diagnoses chart measurements, ΔE00, OECF and WB on the active session.",
        arguments=(),
        renderer=_render_chart_diagnosis,
    )
