"""Read-only MCP resources exposing live session status, parameters, catalogs, and UI elements."""

from __future__ import annotations

from scientific_raw.mcp.controller import ScientificRawAgentController, inspect_operator_catalog
from scientific_raw.mcp.registry import McpCapabilityRegistry


def register_default_resources(
    registry: McpCapabilityRegistry,
    controller: ScientificRawAgentController,
) -> None:
    """Register standard raw-machine:// MCP resources."""
    registry.register_resource(
        uri="raw-machine://session/overview",
        name="Resumen de sesión de Scientific RAW",
        description="Estado en tiempo real de RAW, perfil/manifiesto, preview, carta y Metron CSK.",
        reader=controller.get_session_overview,
    )

    registry.register_resource(
        uri="raw-machine://session/parameters",
        name="Parámetros activos y dominios permitidos",
        description="Configuración actual de procesado/exportación y valores permitidos.",
        reader=controller.get_parameters,
    )

    registry.register_resource(
        uri="raw-machine://catalog/operators",
        name="Catálogo de operadores científicos",
        description="Operadores registrados, versiones, dominios y parámetros.",
        reader=lambda: {"operators": inspect_operator_catalog()},
    )

    registry.register_resource(
        uri="raw-machine://catalog/charts",
        name="Catálogo de cartas de color y tono",
        description="Cartas soportadas para medición CFA, ΔE00, OECF y WB.",
        reader=controller.list_chart_catalog,
    )

    registry.register_resource(
        uri="raw-machine://measurements/current",
        name="Mediciones actuales de carta",
        description="Lecturas CFA, RGB, Lab y ΔE00 de los parches medidos en la sesión.",
        reader=controller.get_chart_measurements,
    )

    registry.register_resource(
        uri="raw-machine://measurements/noise", name="Diagnóstico de ruido CFA",
        description="Estado, procedencia y estadísticas de la evaluación local de ruido.",
        reader=controller.get_noise_diagnostics,
    )
    registry.register_resource(
        uri="raw-machine://measurements/chart-analysis", name="Series de carta",
        description="Curvas OECF, WB y errores de color de la sesión.", reader=controller.get_chart_analysis,
    )

    registry.register_resource(
        uri="raw-machine://ui/elements",
        name="Elementos visuales de la GUI",
        description="Identificadores semánticos (element_id) de controles resaltables en PySide6.",
        reader=controller.list_ui_elements,
    )

    registry.register_resource(
        uri="raw-machine://session/logs",
        name="Consola científica y advertencias",
        description="Últimas entradas del registro de ejecución y advertencias científicas.",
        reader=controller.get_console_logs,
    )

    registry.register_resource(
        uri="raw-machine://batch/status",
        name="Estado del procesamiento por lotes",
        description="Estado en tiempo real del lote activo y del último lote ejecutado.",
        reader=controller.get_batch_status,
    )
