"""Unit tests for Metron CSK Knowledge DB authentication, client, and MCP tools."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from scientific_raw.auth import (
    HttpResponseData,
    KnowledgeAuthError,
    KnowledgeAuthManager,
    RemoteKnowledgeMcpClient,
)
from scientific_raw.mcp import (
    McpProtocolHandler,
    ScientificRawAgentController,
    build_default_registry,
)


def _fake_http_factory(calls: list[dict[str, Any]]) -> Any:
    def _http(
        method: str,
        url: str,
        params: dict[str, Any] | None,
        json_body: dict[str, Any] | None,
        headers: dict[str, str] | None,
        timeout_seconds: float,
    ) -> HttpResponseData:
        calls.append(
            {
                "method": method,
                "url": url,
                "params": params,
                "json_body": json_body,
                "headers": headers,
                "timeout": timeout_seconds,
            }
        )
        if url.endswith("/v1/health"):
            return HttpResponseData(
                status_code=200,
                body_text="{}",
                json_data={
                    "status": "ok",
                    "env": (params or {}).get("env"),
                    "active_release_id": "rel-1",
                },
            )
        if url.endswith("/v1/auth/login"):
            if (json_body or {}).get("password") != "secret":
                return HttpResponseData(status_code=401, body_text="Unauthorized", json_data={})
            return HttpResponseData(
                status_code=200,
                body_text="{}",
                json_data={
                    "access_token": "jwt_token_1234567890abcdef",
                    "token_type": "bearer",
                    "expires_in": 3600,
                    "role": "researcher",
                    "client_id": "raw_machine_gui",
                    "allowed_visibilities": ["public", "internal"],
                    "default_env": "staging",
                },
            )
        if url.endswith("/v1/auth/me"):
            auth = (headers or {}).get("Authorization", "")
            if "expired" in auth:
                return HttpResponseData(status_code=401, body_text="Unauthorized", json_data={})
            return HttpResponseData(
                status_code=200,
                body_text="{}",
                json_data={
                    "subject": "jose",
                    "client_id": "raw_machine_gui",
                    "default_env": "staging",
                },
            )
        if url.endswith("/v1/search"):
            return HttpResponseData(
                status_code=200,
                body_text="{}",
                json_data={
                    "release_id": "secret-rel",
                    "provenance": {"internal": True},
                    "chunk_hits": [
                        {
                            "document_id": "DOC-000001",
                            "snippet": "Linear CFA domain",
                            "review": {"reviewer": "x"},
                        }
                    ],
                },
            )
        if "/v1/entities/" in url:
            return HttpResponseData(
                status_code=200, body_text="{}", json_data={"entity_id": "OPR-000001"}
            )
        if "/v1/documents/" in url:
            return HttpResponseData(
                status_code=200,
                body_text="{}",
                json_data={"document_id": "DOC-000001", "body": "# Doc"},
            )
        if url.endswith("/v1/ui-help"):
            return HttpResponseData(
                status_code=200,
                body_text="{}",
                json_data={"panel_id": (params or {}).get("panel_id")},
            )
        if url.endswith("/v1/protocols/recommend"):
            return HttpResponseData(
                status_code=200, body_text="{}", json_data={"protocols": ["PRT-001"]}
            )
        if url.endswith("/v1/plans/validate"):
            return HttpResponseData(
                status_code=200,
                body_text="{}",
                json_data={"valid": True, "validated_plan_hash": "abc"},
            )
        if url.endswith("/v1/compliance/audit"):
            return HttpResponseData(status_code=200, body_text="{}", json_data={"compliant": True})
        if url.endswith("/v1/diagnostics/infer"):
            return HttpResponseData(
                status_code=200, body_text="{}", json_data={"hypotheses": ["DIA-001"]}
            )
        return HttpResponseData(
            status_code=404, body_text="Not found", json_data={"detail": "missing"}
        )

    return _http


def test_knowledge_auth_lifecycle_and_persistence(tmp_path: Path) -> None:
    calls: list[dict[str, Any]] = []
    store_file = tmp_path / "knowledge_auth.json"
    mgr = KnowledgeAuthManager(
        store_path=store_file,
        auto_load=False,
        http_request_fn=_fake_http_factory(calls),
    )

    assert not mgr.get_snapshot().authenticated
    with pytest.raises(KnowledgeAuthError) as exc_unauth:
        mgr.get_valid_token()
    assert exc_unauth.value.auth_code == "KNOWLEDGE_NOT_AUTHENTICATED"

    health = mgr.check_health(channel="production")
    assert health["status"] == "ok"

    with pytest.raises(KnowledgeAuthError) as exc_bad:
        mgr.login("jose", "wrong")
    assert exc_bad.value.auth_code == "KNOWLEDGE_INVALID_CREDENTIALS"

    snap = mgr.login("jose", "secret", persist_token=True, local_ttl_hours=24.0)
    assert snap.authenticated
    assert snap.username == "jose"
    assert snap.default_channel == "staging"
    assert store_file.is_file()

    # Reload from persisted storage in a fresh manager
    mgr_reloaded = KnowledgeAuthManager(
        store_path=store_file,
        auto_load=True,
        http_request_fn=_fake_http_factory(calls),
    )
    snap2 = mgr_reloaded.get_snapshot()
    assert snap2.authenticated
    assert snap2.username == "jose"
    assert mgr_reloaded.verify_session()["subject"] == "jose"

    # Enforce local TTL expiration
    future = datetime.now(UTC) + timedelta(hours=25)
    assert mgr_reloaded.get_snapshot(now=future).status == "expired"
    with pytest.raises(KnowledgeAuthError) as exc_exp:
        mgr_reloaded.get_valid_token(now=future)
    assert exc_exp.value.auth_code == "KNOWLEDGE_TOKEN_EXPIRED"

    # Updating retention policy to non-persistent removes disk file
    snap3 = mgr_reloaded.update_retention_policy(persist_token=False, local_ttl_hours=None)
    assert not snap3.persist_token
    assert not store_file.is_file()

    snap4 = mgr_reloaded.logout(clear_persisted=True)
    assert snap4.status == "unauthenticated"


def test_remote_knowledge_client_and_mcp_tools(tmp_path: Path) -> None:
    calls: list[dict[str, Any]] = []
    mgr = KnowledgeAuthManager(
        store_path=tmp_path / "auth.json",
        auto_load=False,
        http_request_fn=_fake_http_factory(calls),
    )
    client = RemoteKnowledgeMcpClient(mgr)
    ctrl = ScientificRawAgentController(auth_manager=mgr)
    reg = build_default_registry(ctrl, auth_manager=mgr, knowledge_client=client)
    proto = McpProtocolHandler(reg)

    # Status when unauthenticated
    status_res = proto.handle_payload(
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": "knowledge_auth_status", "arguments": {}},
        }
    )
    assert isinstance(status_res, dict)
    assert status_res["result"]["structuredContent"]["authenticated"] is False
    assert "action_required" in status_res["result"]["structuredContent"]

    # Calling search before login fails cleanly with KNOWLEDGE_NOT_AUTHENTICATED
    search_unauth = proto.handle_payload(
        {
            "jsonrpc": "2.0",
            "id": 2,
            "method": "tools/call",
            "params": {
                "name": "knowledge_search_scientific",
                "arguments": {"query": "demosaicing"},
            },
        }
    )
    assert isinstance(search_unauth, dict)
    assert search_unauth["result"]["isError"] is True
    assert (
        search_unauth["result"]["structuredContent"]["error_code"] == "KNOWLEDGE_NOT_AUTHENTICATED"
    )

    # Login and verify all remote tools + audit key sanitization
    mgr.login("jose", "secret", persist_token=False)
    search_ok = proto.handle_payload(
        {
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {
                "name": "knowledge_search_scientific",
                "arguments": {"query": "demosaicing", "limit": 5},
            },
        }
    )
    assert isinstance(search_ok, dict)
    sc = search_ok["result"]["structuredContent"]
    assert "release_id" not in sc
    assert "provenance" not in sc
    assert "review" not in sc["chunk_hits"][0]
    assert sc["chunk_hits"][0]["document_id"] == "DOC-000001"

    assert client.get_entity_graph_context(entity_id="OPR-000001")["entity_id"] == "OPR-000001"
    assert (
        client.get_document_section_by_anchor(document_id="DOC-000001")["document_id"]
        == "DOC-000001"
    )
    assert (
        client.get_ui_control_documentation(panel_id="input_calibration")["panel_id"]
        == "input_calibration"
    )
    assert client.recommend_protocol(conditions={"raw_linear": True})["protocols"] == ["PRT-001"]
    assert client.validate_plan(plan_json={"steps": []})["valid"] is True
    assert (
        client.audit_compliance(standard_id="STD-000001", metrics={"de2000_mean": 1.0})["compliant"]
        is True
    )
    assert client.infer_diagnostics(symptoms=["banding"])["hypotheses"] == ["DIA-001"]
