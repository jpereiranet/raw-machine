"""Typed configuration and response envelope schemas for scientific_raw.mcp."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from typing import Any

BRIDGE_FILE_ENV_VAR = "SCIENTIFIC_RAW_MCP_BRIDGE_FILE"


def default_bridge_discovery_path() -> Path:
    """Resolve per-user discovery file path outside the repository tree."""
    env_override = os.environ.get(BRIDGE_FILE_ENV_VAR)
    if env_override and env_override.strip():
        return Path(env_override.strip()).expanduser()
    if os.name == "nt":
        local_app_data = os.environ.get("LOCALAPPDATA")
        if local_app_data and local_app_data.strip():
            return Path(local_app_data) / "scientific_raw" / "mcp_bridge.json"
        return Path.home() / ".scientific_raw" / "mcp_bridge.json"
    return Path.home() / ".config" / "scientific_raw" / "mcp_bridge.json"


class McpTransportKind(StrEnum):
    """Supported MCP wire transports."""

    STDIO = "stdio"
    HTTP = "http"


class McpExecutionMode(StrEnum):
    """Runtime attachment topology of an MCP server instance."""

    BRIDGE = "bridge"
    STANDALONE = "standalone"
    GUI_EMBEDDED = "gui_embedded"


@dataclass(frozen=True, slots=True)
class McpServerConfig:
    """Network and discovery settings for local MCP connectivity."""

    host: str = "127.0.0.1"
    port: int = 8766
    endpoint_path: str = "/mcp"
    discovery_path: str = field(default_factory=lambda: str(default_bridge_discovery_path()))
    server_name: str = "scientific-raw-mcp"
    server_version: str = "0.1.0"
    request_timeout_seconds: float = 120.0

    @property
    def http_url(self) -> str:
        path = (
            self.endpoint_path if self.endpoint_path.startswith("/") else f"/{self.endpoint_path}"
        )
        return f"http://{self.host}:{self.port}{path}"

    @property
    def health_url(self) -> str:
        return f"http://{self.host}:{self.port}/health"

    def build_client_config_snippets(self, *, python_executable: str = "python") -> dict[str, Any]:
        """Return ready-to-paste MCP client JSON snippets for Streamable HTTP and stdio bridge."""
        return {
            "streamable_http": {
                "mcpServers": {
                    "scientific-raw": {
                        "url": self.http_url,
                    }
                }
            },
            "stdio_bridge": {
                "mcpServers": {
                    "scientific-raw": {
                        "command": python_executable,
                        "args": [
                            "-m",
                            "scientific_raw.mcp",
                            "serve",
                            "--transport",
                            "stdio",
                            "--mode",
                            "bridge",
                            "--host",
                            self.host,
                            "--port",
                            str(self.port),
                        ],
                    }
                }
            },
        }


@dataclass(frozen=True, slots=True)
class ToolResultEnvelope:
    """Consistent scientific response structure returned to MCP agents."""

    ok: bool
    action: str
    stage: str
    summary: str
    data: dict[str, Any] = field(default_factory=dict)
    warnings: tuple[str, ...] = ()
    mode: str = "strict"
    timestamp_utc: str = field(default_factory=lambda: datetime.now(UTC).isoformat())

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "action": self.action,
            "stage": self.stage,
            "summary": self.summary,
            "data": dict(self.data),
            "warnings": list(self.warnings),
            "mode": self.mode,
            "timestamp_utc": self.timestamp_utc,
        }
