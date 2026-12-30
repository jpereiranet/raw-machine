"""MCP server and agent control plane for Scientific RAW."""

from scientific_raw.mcp.controller import (
    ScientificRawAgentController,
    inspect_operator_catalog,
)
from scientific_raw.mcp.exceptions import (
    McpBridgeConnectionError,
    McpParameterError,
    McpPreconditionError,
    ScientificRawMcpError,
)
from scientific_raw.mcp.registry import McpCapabilityRegistry
from scientific_raw.mcp.schemas import (
    McpExecutionMode,
    McpServerConfig,
    McpTransportKind,
    ToolResultEnvelope,
    default_bridge_discovery_path,
)
from scientific_raw.mcp.server import (
    BridgeHttpClient,
    EmbeddedHttpMcpServer,
    McpProtocolHandler,
    StdioMcpServer,
    build_default_registry,
)
from scientific_raw.mcp.session_state import HeadlessSessionState

__all__ = [
    "BridgeHttpClient",
    "EmbeddedHttpMcpServer",
    "HeadlessSessionState",
    "McpBridgeConnectionError",
    "McpCapabilityRegistry",
    "McpExecutionMode",
    "McpParameterError",
    "McpPreconditionError",
    "McpProtocolHandler",
    "McpServerConfig",
    "McpTransportKind",
    "ScientificRawAgentController",
    "ScientificRawMcpError",
    "StdioMcpServer",
    "ToolResultEnvelope",
    "build_default_registry",
    "default_bridge_discovery_path",
    "inspect_operator_catalog",
]
