"""HTTP REST client for the remote Metron CSK KaaS API (/v1)."""

from __future__ import annotations

import urllib.error
from collections.abc import Callable
from typing import Any

from scientific_raw.auth.exceptions import KnowledgeAuthError
from scientific_raw.auth.manager import KnowledgeAuthManager
from scientific_raw.auth.schemas import ChannelName


class RemoteKnowledgeMcpClient:
    """Thread-safe Metron CSK /v1 REST client backed by KnowledgeAuthManager."""

    def __init__(
        self,
        auth_manager: KnowledgeAuthManager,
        *,
        timeout_seconds: float = 30.0,
        remote_call_fn: Callable[[str, dict[str, Any], str, str], dict[str, Any]] | None = None,
    ) -> None:
        self.auth_manager = auth_manager
        self.timeout_seconds = float(timeout_seconds)
        self._remote_call_fn = remote_call_fn

    def _resolve_channel(
        self,
        channel: ChannelName | None,
        default_channel: ChannelName,
    ) -> ChannelName:
        if channel in ("staging", "production"):
            return channel
        return default_channel

    def _request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Execute an authenticated HTTP request against Metron CSK /v1."""
        token, snap = self.auth_manager.get_valid_token()
        url = f"{snap.server_url}{path}"
        headers = {"Authorization": f"Bearer {token}"}
        try:
            resp = self.auth_manager.perform_http(
                method,
                url,
                params=params,
                json_body=json_body,
                headers=headers,
                timeout_seconds=self.timeout_seconds,
            )
        except (urllib.error.URLError, OSError, TimeoutError, ValueError) as exc:
            raise KnowledgeAuthError(
                f"Fallo de conexión con el servidor Metron CSK '{url}': {exc}",
                code="KNOWLEDGE_REMOTE_CONNECTION_ERROR",
            ) from exc

        status = resp.status_code
        if status == 401:
            self.auth_manager.mark_expired(
                "Token rechazado por el servidor Metron CSK (401 Unauthorized)."
            )
            raise KnowledgeAuthError(
                "El token de Metron CSK ha caducado o fue rechazado (401). "
                "Vuelve a autenticarte desde el menú de la aplicación.",
                code="KNOWLEDGE_TOKEN_EXPIRED",
                status_code=401,
            )
        if status == 403:
            raise KnowledgeAuthError(
                "Acceso denegado (403) en Metron CSK para esta consulta o módulo.",
                code="KNOWLEDGE_FORBIDDEN",
                status_code=403,
            )
        if status == 404:
            detail = ""
            if isinstance(resp.json_data, dict):
                detail = str(resp.json_data.get("detail", ""))
            else:
                detail = resp.body_text
            raise KnowledgeAuthError(
                f"Recurso no encontrado en Metron CSK (404): {detail}",
                code="KNOWLEDGE_NOT_FOUND",
                status_code=404,
            )
        if status >= 400:
            raise KnowledgeAuthError(
                f"Error HTTP {status} al consultar Metron CSK '{url}': {resp.body_text}",
                code="KNOWLEDGE_REMOTE_TOOL_ERROR",
                status_code=status,
            )

        payload = resp.json_data
        if isinstance(payload, dict):
            return payload
        return {"result": payload}

    def call_tool(self, tool_name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        """Compatibility dispatch helper (also used by unit-test mocks)."""
        token, snap = self.auth_manager.get_valid_token()
        if self._remote_call_fn is not None:
            return self._remote_call_fn(tool_name, arguments, snap.server_url, token)

        env = arguments.get("channel") or snap.default_channel
        if tool_name == "search_scientific_knowledge":
            return self._request(
                "GET",
                "/v1/search",
                params={"q": arguments["query"], "limit": arguments.get("limit", 10), "env": env},
            )
        if tool_name == "get_entity_graph_context":
            return self._request(
                "GET",
                f"/v1/entities/{arguments['entity_id']}",
                params={"env": env},
            )
        if tool_name == "get_document_section_by_anchor":
            anchor = arguments.get("anchor") or "preamble"
            return self._request(
                "GET",
                f"/v1/documents/{arguments['document_id']}/sections/{anchor}",
                params={"env": env},
            )
        if tool_name == "get_ui_control_documentation":
            control_id = arguments.get("widget_name") or arguments["panel_id"]
            return self._request(
                "GET",
                "/v1/ui-help",
                params={
                    "app_id": arguments.get("app_id", "scientific_raw"),
                    "panel_id": arguments["panel_id"],
                    "control_id": control_id,
                    "env": env,
                },
            )
        if tool_name == "recommend_protocol":
            return self._request(
                "POST",
                "/v1/protocols/recommend",
                json_body={
                    "app_id": arguments.get("app_id", "scientific_raw"),
                    "conditions": arguments.get("conditions") or {},
                    "env": env,
                },
            )
        if tool_name == "validate_plan":
            return self._request(
                "POST",
                "/v1/plans/validate",
                params={"env": env},
                json_body=arguments["plan_json"],
            )
        if tool_name == "audit_compliance":
            return self._request(
                "POST",
                "/v1/compliance/audit",
                json_body={
                    "standard_id": arguments["standard_id"],
                    "metrics": arguments.get("metrics") or {},
                    "metadata": arguments.get("metadata") or {},
                    "validated_plan_hash": arguments.get("validated_plan_hash"),
                    "env": env,
                },
            )
        if tool_name == "infer_diagnostics":
            return self._request(
                "POST",
                "/v1/diagnostics/infer",
                json_body={"symptoms": arguments.get("symptoms") or [], "env": env},
            )
        raise KnowledgeAuthError(
            f"Operación Metron CSK desconocida: {tool_name}",
            code="KNOWLEDGE_UNKNOWN_OPERATION",
        )

    def search_scientific_knowledge(
        self,
        *,
        query: str,
        query_language: str = "auto",
        queries: list[str] | None = None,
        limit: int = 8,
        channel: ChannelName | None = None,
    ) -> dict[str, Any]:
        _, snap = self.auth_manager.get_valid_token()
        args: dict[str, Any] = {
            "query": query,
            "query_language": query_language,
            "limit": int(limit),
            "channel": self._resolve_channel(channel, snap.default_channel),
        }
        if queries is not None:
            args["queries"] = list(queries)
        return self.call_tool("search_scientific_knowledge", args)

    def get_entity_graph_context(
        self,
        *,
        entity_id: str,
        hops: int = 1,
        channel: ChannelName | None = None,
    ) -> dict[str, Any]:
        _, snap = self.auth_manager.get_valid_token()
        return self.call_tool(
            "get_entity_graph_context",
            {
                "entity_id": entity_id,
                "hops": int(hops),
                "channel": self._resolve_channel(channel, snap.default_channel),
            },
        )

    def get_document_section_by_anchor(
        self,
        *,
        document_id: str,
        anchor: str | None = None,
        language: str | None = None,
        channel: ChannelName | None = None,
    ) -> dict[str, Any]:
        _, snap = self.auth_manager.get_valid_token()
        args: dict[str, Any] = {
            "document_id": document_id,
            "channel": self._resolve_channel(channel, snap.default_channel),
        }
        if anchor is not None:
            args["anchor"] = anchor
        if language is not None:
            args["language"] = language
        return self.call_tool("get_document_section_by_anchor", args)

    def get_ui_control_documentation(
        self,
        *,
        panel_id: str,
        widget_name: str | None = None,
        app_id: str = "scientific_raw",
        channel: ChannelName | None = None,
    ) -> dict[str, Any]:
        _, snap = self.auth_manager.get_valid_token()
        args: dict[str, Any] = {
            "panel_id": panel_id,
            "app_id": app_id,
            "channel": self._resolve_channel(channel, snap.default_channel),
        }
        if widget_name is not None:
            args["widget_name"] = widget_name
        return self.call_tool("get_ui_control_documentation", args)

    def recommend_protocol(
        self,
        *,
        app_id: str = "scientific_raw",
        conditions: dict[str, Any] | None = None,
        channel: ChannelName | None = None,
    ) -> dict[str, Any]:
        _, snap = self.auth_manager.get_valid_token()
        return self.call_tool(
            "recommend_protocol",
            {
                "app_id": app_id,
                "conditions": conditions or {},
                "channel": self._resolve_channel(channel, snap.default_channel),
            },
        )

    def validate_plan(
        self,
        *,
        plan_json: dict[str, Any],
        channel: ChannelName | None = None,
    ) -> dict[str, Any]:
        _, snap = self.auth_manager.get_valid_token()
        return self.call_tool(
            "validate_plan",
            {
                "plan_json": plan_json,
                "channel": self._resolve_channel(channel, snap.default_channel),
            },
        )

    def audit_compliance(
        self,
        *,
        standard_id: str,
        metrics: dict[str, Any],
        metadata: dict[str, Any] | None = None,
        validated_plan_hash: str | None = None,
        channel: ChannelName | None = None,
    ) -> dict[str, Any]:
        _, snap = self.auth_manager.get_valid_token()
        return self.call_tool(
            "audit_compliance",
            {
                "standard_id": standard_id,
                "metrics": metrics,
                "metadata": metadata or {},
                "validated_plan_hash": validated_plan_hash,
                "channel": self._resolve_channel(channel, snap.default_channel),
            },
        )

    def infer_diagnostics(
        self,
        *,
        symptoms: list[str],
        channel: ChannelName | None = None,
    ) -> dict[str, Any]:
        _, snap = self.auth_manager.get_valid_token()
        return self.call_tool(
            "infer_diagnostics",
            {
                "symptoms": list(symptoms),
                "channel": self._resolve_channel(channel, snap.default_channel),
            },
        )
