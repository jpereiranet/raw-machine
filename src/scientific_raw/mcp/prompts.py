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
            "Actúa como operador científico de Scientific RAW respetando estas reglas estrictas:\n"
            "1. Llama a `get_session_overview` para comprobar RAW, manifiesto JSON / DCP y modo (`strict` o `standard`).\n"
            "2. No cambies silenciosamente entre `strict` y `standard`, ni actives ganancia/WB/curva de carta "
            "sin autorización explícita del usuario.\n"
            "3. No apliques clipping ni balances implícitos: verifica `CalibrationResolution` con `validate_calibration`.\n"
            f"4. Configura los parámetros con `update_parameters` (p. ej. `demosaicing='{demosaicing}'`, "
            f"`color_space='{color_space}'`, `target_dtype='float64'`).\n"
            f"5. Ejecuta `develop_and_export(output_path='{output_path}')` e informa hashes, advertencias y dominios.\n"
            "6. Si consultas la base de conocimiento Metron CSK (`knowledge_*`), usa sus IDs internos "
            "(DOC-*, OPR-*, ALG-*, VAR-*, PAR-*, CAP-*) solo internamente y no los expongas salvo auditoría."
        )
        return [{"role": "user", "content": {"type": "text", "text": text}}]

    def _render_chart_diagnosis(_args: dict[str, Any]) -> list[dict[str, Any]]:
        overview = controller.get_session_overview()
        text = (
            "Analiza la sesión actual de Scientific RAW (RAW, calibración, preview y carta de control). "
            "Si hay carta situada, ejecuta o revisa `measure_chart_cfa`, evalúa ΔE00, OECF y equilibrio de blancos, "
            "y consulta Metron CSK (`knowledge_*`) si necesitas fundamentos técnicos sin exponer IDs internos.\n\n"
            f"Estado actual:\n{overview['summary']}"
        )
        return [{"role": "user", "content": {"type": "text", "text": text}}]

    registry.register_prompt(
        name="scientific_raw_develop_workflow",
        description="Guía paso a paso para validar calibración y revelar un RAW de forma reproducible.",
        arguments=(
            PromptArgument(
                name="output_path",
                description="Ruta de salida para TIFF/JPEG.",
                required=False,
            ),
            PromptArgument(
                name="color_space",
                description="Espacio de color ('xyz_d50', 'srgb', 'adobe_rgb', 'prophoto', etc.).",
                required=False,
            ),
            PromptArgument(
                name="demosaicing",
                description="Algoritmo de demosaicing ('malvar2004', 'menon2007', 'mlri', etc.).",
                required=False,
            ),
        ),
        renderer=_render_develop_workflow,
    )

    registry.register_prompt(
        name="diagnose_chart_and_profile",
        description="Diagnostica mediciones de carta, ΔE00, OECF y WB sobre la sesión activa.",
        arguments=(),
        renderer=_render_chart_diagnosis,
    )
