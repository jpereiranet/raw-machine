"""JSON-RPC 2.0 MCP server supporting Streamable HTTP (live GUI) and stdio (bridge/standalone)."""

from __future__ import annotations

import json
import logging
import sys
import threading
import urllib.error
import urllib.parse
import urllib.request
import uuid
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import IO, Any

from pydantic import ValidationError

from scientific_raw.auth.knowledge_client import RemoteKnowledgeMcpClient
from scientific_raw.auth.manager import KnowledgeAuthManager
from scientific_raw.mcp.controller import ScientificRawAgentController
from scientific_raw.mcp.exceptions import McpBridgeConnectionError, ScientificRawMcpError
from scientific_raw.mcp.knowledge_tools import register_knowledge_tools
from scientific_raw.mcp.prompts import register_default_prompts
from scientific_raw.mcp.registry import McpCapabilityRegistry
from scientific_raw.mcp.resources import register_default_resources
from scientific_raw.mcp.schemas import McpExecutionMode, McpServerConfig
from scientific_raw.mcp.tools import register_default_tools

SUPPORTED_PROTOCOL_VERSIONS: tuple[str, ...] = ("2025-03-26", "2024-11-05")
_logger = logging.getLogger(__name__)


def build_default_registry(
    controller: ScientificRawAgentController,
    *,
    auth_manager: KnowledgeAuthManager | None = None,
    knowledge_client: RemoteKnowledgeMcpClient | None = None,
    extra_registrars: tuple[
        Callable[[McpCapabilityRegistry, ScientificRawAgentController], None], ...
    ] = (),
) -> McpCapabilityRegistry:
    """Create a capability registry populated with Scientific RAW and Metron CSK tools."""
    registry = McpCapabilityRegistry()
    registry.busy_snapshot = lambda: controller.session.tasks.snapshot()["active"]
    if controller._window() is None:
        registry.headless_tasks = controller.session.tasks
    register_default_tools(registry, controller)
    register_default_resources(registry, controller)
    register_default_prompts(registry, controller)
    resolved_auth = auth_manager or (
        knowledge_client.auth_manager
        if knowledge_client is not None
        else controller.auth_manager or KnowledgeAuthManager()
    )
    resolved_kb_client = knowledge_client or RemoteKnowledgeMcpClient(resolved_auth)
    register_knowledge_tools(registry, resolved_auth, resolved_kb_client)
    for fn in extra_registrars:
        fn(registry, controller)
    return registry


def _jsonrpc_result(req_id: Any, result: dict[str, Any]) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "result": result}


def _jsonrpc_error(
    req_id: Any,
    code: int,
    message: str,
    *,
    data: Any = None,
) -> dict[str, Any]:
    err: dict[str, Any] = {"code": code, "message": message}
    if data is not None:
        err["data"] = data
    return {"jsonrpc": "2.0", "id": req_id, "error": err}


class McpProtocolHandler:
    """Transport-independent MCP JSON-RPC 2.0 dispatcher."""

    def __init__(
        self,
        registry: McpCapabilityRegistry,
        config: McpServerConfig | None = None,
        *,
        dispatch_wrapper: Callable[[Callable[[], Any]], Any] | None = None,
        on_background_tool_executed: Callable[[str], None] | None = None,
        on_tool_started: Callable[[str, str], None] | None = None,
        on_tool_finished: Callable[[str, str, bool], None] | None = None,
    ) -> None:
        self.registry = registry
        self.config = config or McpServerConfig()
        self._dispatch_wrapper = dispatch_wrapper
        self._on_background_tool_executed = on_background_tool_executed
        self._on_tool_started = on_tool_started
        self._on_tool_finished = on_tool_finished

    def _run_guarded(self, fn: Callable[[], Any]) -> Any:
        if self._dispatch_wrapper is not None:
            return self._dispatch_wrapper(fn)
        return fn()

    def handle_payload(self, payload: Any) -> dict[str, Any] | list[dict[str, Any]] | None:
        """Process a parsed JSON-RPC object or batch list; return None for notifications."""
        if isinstance(payload, list):
            if not payload:
                return _jsonrpc_error(None, -32600, "Invalid empty JSON-RPC batch.")
            responses: list[dict[str, Any]] = []
            for item in payload:
                resp = self._handle_single(item)
                if resp is not None:
                    responses.append(resp)
            return responses if responses else None
        return self._handle_single(payload)

    def _handle_single(self, message: Any) -> dict[str, Any] | None:
        if not isinstance(message, dict) or message.get("jsonrpc") != "2.0":
            return _jsonrpc_error(None, -32600, "Invalid JSON-RPC 2.0 request.")

        method = message.get("method")
        has_id = "id" in message
        req_id = message.get("id")
        params = message.get("params") or {}
        if not isinstance(method, str):
            return _jsonrpc_error(req_id, -32600, "Missing or non-string 'method'.")
        if not isinstance(params, dict):
            return _jsonrpc_error(req_id, -32602, "JSON-RPC 'params' must be an object.")

        if not has_id or method.startswith("notifications/"):
            return None

        if method == "initialize":
            requested_ver = str(params.get("protocolVersion", SUPPORTED_PROTOCOL_VERSIONS[0]))
            negotiated = (
                requested_ver
                if requested_ver in SUPPORTED_PROTOCOL_VERSIONS
                else SUPPORTED_PROTOCOL_VERSIONS[0]
            )
            return _jsonrpc_result(
                req_id,
                {
                    "protocolVersion": negotiated,
                    "capabilities": {
                        "tools": {"listChanged": False},
                        "resources": {"subscribe": False, "listChanged": False},
                        "prompts": {"listChanged": False},
                    },
                    "serverInfo": {
                        "name": self.config.server_name,
                        "version": self.config.server_version,
                    },
                    "instructions": (
                        "Servidor MCP de Scientific RAW (raw-machine). "
                        "Consulta siempre 'get_session_overview' primero para conocer el RAW cargado, "
                        "el manifiesto JSON o DCP, el modo ('strict' o 'standard') y las mediciones de carta. "
                        "Respeta los principios científicos: no cambies silenciosamente entre 'strict' y "
                        "'standard', ni apliques WB/ganancia/curva sin autorización explícita. "
                        "Además dispones de herramientas 'knowledge_*' ('knowledge_auth_status', "
                        "'knowledge_search_scientific', 'knowledge_get_entity_context', "
                        "'knowledge_get_document_section', 'knowledge_get_ui_help', etc.) para "
                        "consultar la base de conocimiento Metron CSK cuando el usuario esté autenticado. "
                        "Regla de privacidad UX: utiliza los IDs internos de Metron CSK (DOC-*, OPR-*, "
                        "ALG-*, VAR-*, PAR-*, CAP-*, release_id, provenance) solo de forma interna; "
                        "no los muestres al usuario final salvo que solicite auditoría interna."
                    ),
                },
            )

        if method == "ping":
            return _jsonrpc_result(req_id, {})

        if method == "tools/list":
            return _jsonrpc_result(req_id, {"tools": self.registry.list_tools()})

        if method == "tools/call":
            tool_name = params.get("name")
            tool_args = params.get("arguments") or {}
            if not isinstance(tool_name, str):
                return _jsonrpc_error(req_id, -32602, "tools/call requires string 'name'.")
            if not isinstance(tool_args, dict):
                return _jsonrpc_error(req_id, -32602, "tools/call 'arguments' must be an object.")
            try:
                tool_def = self.registry.get_tool(tool_name)
            except KeyError:
                return _jsonrpc_error(req_id, -32602, f"Unknown tool '{tool_name}'.")

            if self._on_tool_started is not None:
                self._on_tool_started(tool_name, tool_def.stage)
            tool_succeeded = False
            try:
                if tool_def.run_on_main_thread:
                    result_dict = self._run_guarded(
                        lambda: self.registry.call_tool(tool_name, tool_args)
                    )
                else:
                    result_dict = self.registry.call_tool(tool_name, tool_args)
                    if self._on_background_tool_executed is not None:
                        self._on_background_tool_executed(tool_name)
                tool_succeeded = True
            except ScientificRawMcpError as exc:
                err_payload = exc.to_dict()
                return _jsonrpc_result(
                    req_id,
                    {
                        "content": [
                            {
                                "type": "text",
                                "text": json.dumps(err_payload, indent=2, ensure_ascii=False),
                            }
                        ],
                        "structuredContent": err_payload,
                        "isError": True,
                    },
                )
            except ValidationError as exc:
                err_payload = {
                    "error_code": "ARGUMENT_VALIDATION_ERROR",
                    "message": str(exc),
                    "errors": json.loads(exc.json()),
                }
                return _jsonrpc_result(
                    req_id,
                    {
                        "content": [
                            {
                                "type": "text",
                                "text": json.dumps(err_payload, indent=2, ensure_ascii=False),
                            }
                        ],
                        "structuredContent": err_payload,
                        "isError": True,
                    },
                )
            except Exception as exc:  # noqa: BLE001
                err_payload = {
                    "error_code": "EXECUTION_ERROR",
                    "exception_type": type(exc).__name__,
                    "message": str(exc),
                }
                return _jsonrpc_result(
                    req_id,
                    {
                        "content": [
                            {
                                "type": "text",
                                "text": json.dumps(err_payload, indent=2, ensure_ascii=False),
                            }
                        ],
                        "structuredContent": err_payload,
                        "isError": True,
                    },
                )
            finally:
                if self._on_tool_finished is not None:
                    self._on_tool_finished(tool_name, tool_def.stage, tool_succeeded)

            return _jsonrpc_result(
                req_id,
                {
                    "content": [
                        {
                            "type": "text",
                            "text": json.dumps(result_dict, indent=2, ensure_ascii=False),
                        }
                    ],
                    "structuredContent": result_dict,
                    "isError": False,
                },
            )

        if method == "resources/list":
            return _jsonrpc_result(req_id, {"resources": self.registry.list_resources()})

        if method == "resources/templates/list":
            return _jsonrpc_result(req_id, {"resourceTemplates": []})

        if method == "resources/read":
            uri = params.get("uri")
            if not isinstance(uri, str):
                return _jsonrpc_error(req_id, -32602, "resources/read requires string 'uri'.")
            try:
                mime, val = self._run_guarded(lambda: self.registry.read_resource(uri))
            except KeyError:
                return _jsonrpc_error(req_id, -32602, f"Unknown resource URI '{uri}'.")
            except ScientificRawMcpError as exc:
                return _jsonrpc_error(req_id, -32000, exc.message, data=exc.to_dict())
            text_val = (
                val if isinstance(val, str) else json.dumps(val, indent=2, ensure_ascii=False)
            )
            return _jsonrpc_result(
                req_id,
                {"contents": [{"uri": uri, "mimeType": mime, "text": text_val}]},
            )

        if method == "prompts/list":
            return _jsonrpc_result(req_id, {"prompts": self.registry.list_prompts()})

        if method == "prompts/get":
            pname = params.get("name")
            pargs = params.get("arguments") or {}
            if not isinstance(pname, str):
                return _jsonrpc_error(req_id, -32602, "prompts/get requires string 'name'.")
            try:
                desc, msgs = self._run_guarded(
                    lambda: self.registry.get_prompt_messages(pname, pargs)
                )
            except KeyError:
                return _jsonrpc_error(req_id, -32602, f"Unknown prompt '{pname}'.")
            return _jsonrpc_result(req_id, {"description": desc, "messages": msgs})

        return _jsonrpc_error(req_id, -32601, f"Method not found: '{method}'.")


_LOOPBACK_NAMES = frozenset({"127.0.0.1", "localhost", "::1"})
_WILDCARD_HOSTS = frozenset({"", "0.0.0.0", "::"})


def _host_name(netloc_or_url: str) -> str | None:
    """Host name of a ``Host`` header or an ``Origin`` URL; ``None`` when it has none."""
    text = netloc_or_url if "//" in netloc_or_url else f"//{netloc_or_url}"
    try:
        return urllib.parse.urlsplit(text).hostname
    except ValueError:
        return None


def _foreign_request(headers: Any, bound_host: str) -> str | None:
    """Why a request may come from a web page rather than a local client, or ``None``.

    A browser sends ``Origin`` on cross-site requests and, after DNS rebinding, a foreign
    ``Host``. A wildcard bind is a deliberate exposure: any ``Host`` name is then accepted.
    """
    allowed = _LOOPBACK_NAMES | {bound_host.strip("[]").lower()}
    if bound_host not in _WILDCARD_HOSTS and _host_name(headers.get("Host", "")) not in allowed:
        return "Host not allowed"
    origin = headers.get("Origin")
    if origin is not None and _host_name(origin) not in allowed:
        return "Origin not allowed"
    return None


class EmbeddedHttpMcpServer:
    """Thread-hosted Streamable HTTP MCP server for live GUI or headless daemon operation."""

    def __init__(
        self,
        protocol: McpProtocolHandler,
        config: McpServerConfig | None = None,
        *,
        health_provider: Callable[[], dict[str, Any]] | None = None,
    ) -> None:
        self.protocol = protocol
        self.config = config or McpServerConfig()
        self._health_provider = health_provider
        self._httpd: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None
        self._session_id = uuid.uuid4().hex
        self._bound_port: int = self.config.port

    @property
    def is_running(self) -> bool:
        return self._httpd is not None and self._thread is not None and self._thread.is_alive()

    @property
    def http_url(self) -> str:
        path = (
            self.config.endpoint_path
            if self.config.endpoint_path.startswith("/")
            else f"/{self.config.endpoint_path}"
        )
        return f"http://{self.config.host}:{self._bound_port}{path}"

    @property
    def health_url(self) -> str:
        return f"http://{self.config.host}:{self._bound_port}/health"

    @property
    def bound_port(self) -> int:
        return self._bound_port

    def start(self) -> str:
        """Start background HTTP listener and publish discovery file."""
        if self.is_running:
            return self.http_url

        outer = self

        class _Handler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                return

            def _send_json(self, status: int, body: Any) -> None:
                raw = json.dumps(body, ensure_ascii=False).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(raw)))
                self.send_header("Mcp-Session-Id", outer._session_id)
                self.end_headers()
                self.wfile.write(raw)

            def _refuse_foreign(self) -> bool:
                reason = _foreign_request(self.headers, outer.config.host)
                if reason is not None:
                    self._send_json(403, {"error": reason})
                return reason is not None

            def do_GET(self) -> None:  # noqa: N802
                if self._refuse_foreign():
                    return
                req_path = self.path.split("?", 1)[0]
                if req_path == "/health":
                    extra = outer._health_provider() if outer._health_provider is not None else {}
                    self._send_json(
                        200,
                        {
                            "status": "ok",
                            "server_name": outer.config.server_name,
                            "server_version": outer.config.server_version,
                            "http_url": outer.http_url,
                            **extra,
                        },
                    )
                    return
                if req_path == outer.config.endpoint_path:
                    self.send_response(405)
                    self.send_header("Allow", "POST, DELETE")
                    self.end_headers()
                    return
                self._send_json(404, {"error": "Not found"})

            def do_DELETE(self) -> None:  # noqa: N802
                if self._refuse_foreign():
                    return
                self.send_response(204)
                self.end_headers()

            def do_POST(self) -> None:  # noqa: N802
                req_path = self.path.split("?", 1)[0]
                if req_path != outer.config.endpoint_path:
                    self._send_json(404, {"error": f"Use '{outer.config.endpoint_path}'."})
                    return
                length = int(self.headers.get("Content-Length", "0"))
                raw_body = self.rfile.read(length) if length > 0 else b""
                # The body is consumed first so that the refusal reaches the client.
                if self._refuse_foreign():
                    return
                # A page can post other types without a preflight; JSON needs one we never grant.
                media_type = self.headers.get("Content-Type", "").split(";")[0].strip().lower()
                if media_type != "application/json":
                    self._send_json(415, {"error": "Content-Type must be application/json"})
                    return
                try:
                    parsed = json.loads(raw_body.decode("utf-8"))
                except Exception as exc:  # noqa: BLE001
                    self._send_json(400, _jsonrpc_error(None, -32700, f"Parse error: {exc}"))
                    return
                response = outer.protocol.handle_payload(parsed)
                if response is None:
                    self.send_response(202)
                    self.send_header("Mcp-Session-Id", outer._session_id)
                    self.end_headers()
                    return
                self._send_json(200, response)

        httpd = ThreadingHTTPServer((self.config.host, self.config.port), _Handler)
        self._httpd = httpd
        self._bound_port = int(httpd.server_address[1])
        thread = threading.Thread(
            target=httpd.serve_forever,
            name="ScientificRawMcpHttp",
            daemon=True,
        )
        self._thread = thread
        thread.start()
        self._write_discovery()
        return self.http_url

    def stop(self) -> None:
        """Stop background HTTP listener and remove discovery file."""
        httpd = self._httpd
        thread = self._thread
        self._httpd = None
        self._thread = None
        if httpd is not None:
            httpd.shutdown()
            httpd.server_close()
        if thread is not None and thread.is_alive():
            thread.join(timeout=2.0)
        self._remove_discovery()

    def _write_discovery(self) -> None:
        if not self.config.discovery_path:
            return
        p = Path(self.config.discovery_path)
        try:
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(
                json.dumps(
                    {
                        "server_name": self.config.server_name,
                        "server_version": self.config.server_version,
                        "host": self.config.host,
                        "port": self._bound_port,
                        "http_url": self.http_url,
                        "health_url": self.health_url,
                    },
                    indent=2,
                )
                + "\n",
                encoding="utf-8",
            )
        except OSError:
            pass

    def _remove_discovery(self) -> None:
        if not self.config.discovery_path:
            return
        try:
            Path(self.config.discovery_path).unlink(missing_ok=True)
        except OSError:
            pass


class BridgeHttpClient:
    """HTTP JSON-RPC client used by stdio bridges and CLI status commands."""

    def __init__(self, config: McpServerConfig | None = None) -> None:
        self.config = config or McpServerConfig()

    def resolve_endpoint(self) -> str:
        if self.config.discovery_path:
            disc = Path(self.config.discovery_path)
            if disc.is_file():
                try:
                    payload = json.loads(disc.read_text(encoding="utf-8"))
                    url = str(payload.get("http_url", "")).strip()
                    if url:
                        return url
                except (
                    OSError,
                    UnicodeDecodeError,
                    json.JSONDecodeError,
                    ValueError,
                    TypeError,
                ) as exc:
                    _logger.warning(
                        "No se pudo leer el archivo de descubrimiento MCP '%s': %s", disc, exc
                    )
        return self.config.http_url

    def check_health(self) -> dict[str, Any]:
        endpoint = self.resolve_endpoint()
        base = endpoint.rsplit("/", 1)[0]
        health_url = f"{base}/health"
        req = urllib.request.Request(health_url, method="GET")
        try:
            with urllib.request.urlopen(req, timeout=3.0) as resp:
                data: dict[str, Any] = json.loads(resp.read().decode("utf-8"))
                return data
        except (urllib.error.URLError, OSError, ValueError) as exc:
            raise McpBridgeConnectionError(
                f"No hay ninguna instancia activa de la GUI con MCP en '{endpoint}'. "
                "Abre 'scientific-raw gui --mcp' o activa MCP en el menú 'Agente IA (MCP)'.",
                endpoint=endpoint,
            ) from exc

    def send_jsonrpc(self, message: dict[str, Any]) -> dict[str, Any] | None:
        endpoint = self.resolve_endpoint()
        raw = json.dumps(message).encode("utf-8")
        req = urllib.request.Request(
            endpoint,
            data=raw,
            headers={"Content-Type": "application/json", "Accept": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=self.config.request_timeout_seconds) as resp:
                if resp.status == 202:
                    return None
                body = resp.read().decode("utf-8").strip()
                if not body:
                    return None
                parsed: dict[str, Any] = json.loads(body)
                return parsed
        except (urllib.error.URLError, OSError) as exc:
            raise McpBridgeConnectionError(
                f"No se pudo conectar con la interfaz gráfica en '{endpoint}'. "
                "Asegúrate de haber lanzado 'scientific-raw gui --mcp' o activado el servidor "
                "desde el menú 'Agente IA (MCP)'.",
                endpoint=endpoint,
            ) from exc


class StdioMcpServer:
    """Newline-delimited JSON-RPC 2.0 MCP server over stdin/stdout (standalone or GUI bridge)."""

    def __init__(
        self,
        *,
        mode: McpExecutionMode = McpExecutionMode.BRIDGE,
        config: McpServerConfig | None = None,
        controller: ScientificRawAgentController | None = None,
    ) -> None:
        self.mode = mode
        self.config = config or McpServerConfig()
        self.controller = controller or ScientificRawAgentController()
        self.local_registry = build_default_registry(self.controller)
        self.local_protocol = McpProtocolHandler(self.local_registry, self.config)
        self.bridge_client = BridgeHttpClient(self.config)

    def handle_message(self, message: Any) -> dict[str, Any] | list[dict[str, Any]] | None:
        """Route a JSON-RPC message locally or through the live GUI HTTP bridge."""
        if self.mode is McpExecutionMode.STANDALONE or not isinstance(message, dict):
            return self.local_protocol.handle_payload(message)

        method = message.get("method", "")
        if method in {
            "initialize",
            "ping",
            "tools/list",
            "resources/list",
            "resources/templates/list",
            "prompts/list",
        } or str(method).startswith("notifications/"):
            return self.local_protocol.handle_payload(message)

        try:
            return self.bridge_client.send_jsonrpc(message)
        except McpBridgeConnectionError as exc:
            req_id = message.get("id")
            if method == "tools/call":
                err_payload = exc.to_dict()
                return _jsonrpc_result(
                    req_id,
                    {
                        "content": [
                            {
                                "type": "text",
                                "text": json.dumps(err_payload, indent=2, ensure_ascii=False),
                            }
                        ],
                        "structuredContent": err_payload,
                        "isError": True,
                    },
                )
            return _jsonrpc_error(req_id, -32000, exc.message, data=exc.to_dict())

    def serve_streams(
        self,
        stdin: IO[str] | None = None,
        stdout: IO[str] | None = None,
    ) -> int:
        """Run blocking MCP stdio loop until EOF."""
        in_stream = stdin if stdin is not None else sys.stdin
        out_stream = stdout if stdout is not None else sys.stdout
        if stdin is None and hasattr(in_stream, "reconfigure"):
            in_stream.reconfigure(encoding="utf-8")
        if stdout is None and hasattr(out_stream, "reconfigure"):
            out_stream.reconfigure(encoding="utf-8")

        while True:
            raw_line = in_stream.readline()
            if raw_line == "":
                break
            line = raw_line.strip()
            if not line:
                continue
            try:
                parsed = json.loads(line)
            except json.JSONDecodeError as exc:
                err = _jsonrpc_error(None, -32700, f"Invalid JSON: {exc}")
                out_stream.write(json.dumps(err, ensure_ascii=True) + "\n")
                out_stream.flush()
                continue

            resp = self.handle_message(parsed)
            if resp is not None:
                out_stream.write(json.dumps(resp, ensure_ascii=True) + "\n")
                out_stream.flush()
        return 0
