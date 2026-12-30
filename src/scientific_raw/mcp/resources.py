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
        name="Scientific RAW session summary",
        description="Live state of RAW, profile/manifest, preview, chart and Metron CSK.",
        reader=controller.get_session_overview,
    )

    registry.register_resource(
        uri="raw-machine://session/parameters",
        name="Active parameters and allowed domains",
        description="Current processing/export configuration and allowed values.",
        reader=controller.get_parameters,
    )

    registry.register_resource(
        uri="raw-machine://catalog/operators",
        name="Scientific operator catalog",
        description="Registered operators, versions, domains and parameters.",
        reader=lambda: {"operators": inspect_operator_catalog()},
    )

    registry.register_resource(
        uri="raw-machine://catalog/charts",
        name="Color and tone chart catalog",
        description="Charts supported for CFA, ΔE00, OECF and WB measurement.",
        reader=controller.list_chart_catalog,
    )

    registry.register_resource(
        uri="raw-machine://measurements/current",
        name="Current chart measurements",
        description="CFA, RGB, Lab and ΔE00 readings of the patches measured in the session.",
        reader=controller.get_chart_measurements,
    )

    registry.register_resource(
        uri="raw-machine://measurements/noise",
        name="CFA noise diagnostics",
        description="Status, provenance and statistics of the local noise evaluation.",
        reader=controller.get_noise_diagnostics,
    )
    registry.register_resource(
        uri="raw-machine://measurements/chart-analysis",
        name="Chart series",
        description="OECF, WB and color error curves of the session.",
        reader=controller.get_chart_analysis,
    )

    registry.register_resource(
        uri="raw-machine://ui/elements",
        name="Visual GUI elements",
        description="Semantic identifiers (element_id) of the PySide6 controls that can be highlighted.",
        reader=controller.list_ui_elements,
    )

    registry.register_resource(
        uri="raw-machine://session/logs",
        name="Scientific console and warnings",
        description="Latest entries of the execution log and scientific warnings.",
        reader=controller.get_console_logs,
    )

    registry.register_resource(
        uri="raw-machine://batch/status",
        name="Batch processing status",
        description="Live status of the active batch and the last one run.",
        reader=controller.get_batch_status,
    )
