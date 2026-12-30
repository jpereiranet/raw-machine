"""The local MCP HTTP server must not act on requests coming from web pages."""

from __future__ import annotations

import http.client
import json
from collections.abc import Iterator
from pathlib import Path

import pytest

from scientific_raw.mcp.controller import ScientificRawAgentController
from scientific_raw.mcp.schemas import McpServerConfig
from scientific_raw.mcp.server import (
    EmbeddedHttpMcpServer,
    McpProtocolHandler,
    build_default_registry,
)

_CALL = json.dumps(
    {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {"name": "update_parameters", "arguments": {"exposure_ev": 3.0}},
    }
).encode()


@pytest.fixture
def running(tmp_path: Path) -> Iterator[tuple[ScientificRawAgentController, int]]:
    config = McpServerConfig(port=0, discovery_path=str(tmp_path / "bridge.json"))
    controller = ScientificRawAgentController()
    protocol = McpProtocolHandler(build_default_registry(controller), config)
    server = EmbeddedHttpMcpServer(protocol, config)
    server.start()
    try:
        yield controller, server.bound_port
    finally:
        server.stop()


def _request(port: int, method: str, path: str, headers: dict[str, str]) -> int:
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
    try:
        connection.request(method, path, body=_CALL if method == "POST" else None, headers=headers)
        response = connection.getresponse()
        response.read()
        return response.status
    finally:
        connection.close()


@pytest.mark.parametrize(
    ("headers", "status"),
    [
        ({"Content-Type": "text/plain"}, 415),
        ({}, 415),
        ({"Content-Type": "application/json", "Origin": "http://evil.example"}, 403),
        ({"Content-Type": "application/json", "Origin": "null"}, 403),
        ({"Content-Type": "application/json", "Host": "evil.example"}, 403),
        ({"Content-Type": "application/json", "Host": "127.0.0.1.evil.example"}, 403),
    ],
)
def test_web_requests_have_no_effect(
    running: tuple[ScientificRawAgentController, int], headers: dict[str, str], status: int
) -> None:
    controller, port = running
    assert _request(port, "POST", "/mcp", headers) == status
    assert controller.session.params.exposure_ev == 0.0


@pytest.mark.parametrize(
    "headers",
    [
        {"Content-Type": "application/json"},
        {"Content-Type": "Application/JSON; charset=utf-8", "Origin": "http://localhost:3000"},
    ],
)
def test_local_clients_are_served(
    running: tuple[ScientificRawAgentController, int], headers: dict[str, str]
) -> None:
    controller, port = running
    assert _request(port, "POST", "/mcp", headers) == 200
    assert controller.session.params.exposure_ev == 3.0


@pytest.mark.parametrize(("method", "path"), [("GET", "/health"), ("DELETE", "/mcp")])
def test_other_methods_refuse_a_foreign_host(
    running: tuple[ScientificRawAgentController, int], method: str, path: str
) -> None:
    _, port = running
    assert _request(port, method, path, {"Host": "evil.example"}) == 403
