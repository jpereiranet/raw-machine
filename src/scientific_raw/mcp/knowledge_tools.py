"""Federated MCP tools bridging the local Scientific RAW agent to Metron CSK."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

from scientific_raw.auth.exceptions import KnowledgeAuthError
from scientific_raw.auth.knowledge_client import RemoteKnowledgeMcpClient
from scientific_raw.auth.manager import KnowledgeAuthManager
from scientific_raw.mcp.exceptions import ScientificRawMcpError
from scientific_raw.mcp.registry import McpCapabilityRegistry


class _EmptyKnowledgeArgs(BaseModel):
    pass


class _KnowledgeSearchArgs(BaseModel):
    query: str = Field(
        min_length=1,
        max_length=400,
        description="Scientific query or technical term (ES/EN, IDs ALG/MET/VAR/DOC, DNG/DCP).",
    )
    query_language: Literal["auto", "es", "en"] = Field(
        default="auto",
        description="Query language ('auto', 'es' or 'en').",
    )
    queries: list[str] | None = Field(
        default=None,
        max_length=4,
        description="Optional list of up to 4 bilingual variants or rephrasings.",
    )
    limit: int = Field(
        default=8,
        ge=1,
        le=25,
        description="Maximum number of results to return.",
    )
    channel: Literal["staging", "production"] | None = Field(
        default=None,
        description=(
            "Publication channel ('staging' or 'production'). By default, the user's one."
        ),
    )


class _KnowledgeEntityArgs(BaseModel):
    entity_id: str = Field(
        min_length=3,
        max_length=32,
        description=(
            "Canonical identifier of the entity (e.g. 'ALG-000001', 'MET-000002', 'OPR-000015')."
        ),
    )
    hops: int = Field(
        default=1,
        ge=1,
        le=2,
        description="Depth of relations in the scientific graph (1 or 2 hops).",
    )
    channel: Literal["staging", "production"] | None = Field(
        default=None,
        description="Publication channel ('staging' or 'production').",
    )


class _KnowledgeDocumentArgs(BaseModel):
    document_id: str = Field(
        min_length=3,
        max_length=32,
        description="SSR document identifier (e.g. 'DOC-000014', 'DOC-000172').",
    )
    anchor: str | None = Field(
        default=None,
        description="Optional section anchor {#...} without the '#'.",
    )
    language: Literal["es", "en"] | None = Field(
        default=None,
        description="Optional language of the document ('es' or 'en').",
    )
    channel: Literal["staging", "production"] | None = Field(
        default=None,
        description="Publication channel ('staging' or 'production').",
    )


class _KnowledgeUiHelpArgs(BaseModel):
    panel_id: str = Field(
        min_length=1,
        max_length=120,
        description="Identifier of the Qt panel or section (e.g. 'input_calibration', 'color_wb').",
    )
    widget_name: str | None = Field(
        default=None,
        description="Optional name of the specific widget inside the panel.",
    )
    app_id: str = Field(
        default="scientific_raw",
        description="Application identifier registered in Metron CSK.",
    )
    channel: Literal["staging", "production"] | None = Field(
        default=None,
        description="Publication channel ('staging' or 'production').",
    )


class _KnowledgeRecommendProtocolArgs(BaseModel):
    app_id: str = Field(default="scientific_raw", description="Application ID.")
    conditions: dict[str, Any] = Field(
        default_factory=dict,
        description="Observed conditions (e.g. {'raw_linear_domain': True}).",
    )
    channel: Literal["staging", "production"] | None = Field(
        default=None,
        description="Publication channel ('staging' or 'production').",
    )


class _KnowledgeValidatePlanArgs(BaseModel):
    plan_json: dict[str, Any] = Field(
        description="Structured execution plan (ExecutionPlan) to validate against Metron CSK."
    )
    channel: Literal["staging", "production"] | None = Field(
        default=None,
        description="Publication channel ('staging' or 'production').",
    )


class _KnowledgeAuditComplianceArgs(BaseModel):
    standard_id: str = Field(
        min_length=3,
        max_length=32,
        description="ID of the standard package STD-xxxxxx (e.g. 'STD-000001').",
    )
    metrics: dict[str, Any] = Field(
        default_factory=dict,
        description="Measured metrics (e.g. {'de2000_mean': 1.1}).",
    )
    metadata: dict[str, Any] = Field(
        default_factory=dict,
        description="Condition metadata (e.g. {'de2000_sl1': True}).",
    )
    validated_plan_hash: str | None = Field(
        default=None,
        description="Hash returned by knowledge_validate_plan.",
    )
    channel: Literal["staging", "production"] | None = Field(
        default=None,
        description="Publication channel ('staging' or 'production').",
    )


class _KnowledgeInferDiagnosticsArgs(BaseModel):
    symptoms: list[str] = Field(
        default_factory=list,
        description="List of observed symptoms (e.g. ['banding', 'clipped_white']).",
    )
    channel: Literal["staging", "production"] | None = Field(
        default=None,
        description="Publication channel ('staging' or 'production').",
    )


_AUDIT_KEYS = frozenset({"provenance", "review", "release_id"})


def _sanitize_knowledge_payload(value: Any) -> Any:
    """Strip internal audit/provenance fields while keeping graph navigation keys for the agent."""
    if isinstance(value, dict):
        return {
            k: _sanitize_knowledge_payload(v)
            for k, v in value.items()
            if k not in _AUDIT_KEYS
        }
    if isinstance(value, list):
        return [_sanitize_knowledge_payload(item) for item in value]
    return value


def _translate_auth_error(exc: KnowledgeAuthError) -> ScientificRawMcpError:
    return ScientificRawMcpError(
        exc.message,
        code=exc.auth_code,
        error_code=exc.code,
        stage="knowledge",
        details=exc.details,
    )


def register_knowledge_tools(
    registry: McpCapabilityRegistry,
    auth_manager: KnowledgeAuthManager,
    client: RemoteKnowledgeMcpClient,
) -> None:
    """Register remote Metron CSK Knowledge DB tools on the local MCP capability registry."""

    def _auth_status(_args: dict[str, Any]) -> dict[str, Any]:
        snap = auth_manager.get_snapshot()
        payload = snap.to_dict()
        if not snap.authenticated:
            payload["action_required"] = (
                "The user must sign in through the 'AI Agent (MCP) -> Knowledge DB Authentication...' "
                "window to enable the queries."
            )
        return payload

    def _wrap_call(fn: Any, args: dict[str, Any]) -> dict[str, Any]:
        try:
            res = _sanitize_knowledge_payload(fn(**args))
            return dict(res) if isinstance(res, dict) else {"result": res}
        except KnowledgeAuthError as exc:
            raise _translate_auth_error(exc) from exc

    registry.register_tool(
        name="knowledge_auth_status",
        description=(
            "Checks whether the user session against the remote scientific knowledge base (Metron CSK / "
            "Knowledge DB) is authenticated, active and not expired (without exposing credentials or "
            "tokens)."
        ),
        args_model=_EmptyKnowledgeArgs,
        handler=_auth_status,
        stage="knowledge",
        read_only=True,
        tags=("knowledge", "auth", "status"),
        run_on_main_thread=False,
    )

    registry.register_tool(
        name="knowledge_search_scientific",
        description=(
            "Queries the remote scientific knowledge base (Metron CSK) for mathematical foundations, "
            "models, metrics, diagnostics and application usage. Requires a session signed in through "
            "'AI Agent (MCP) -> Knowledge DB Authentication...'."
        ),
        args_model=_KnowledgeSearchArgs,
        handler=lambda args: _wrap_call(client.search_scientific_knowledge, args),
        stage="knowledge",
        read_only=True,
        tags=("knowledge", "search", "rag"),
        run_on_main_thread=False,
    )

    registry.register_tool(
        name="knowledge_get_entity_context",
        description=(
            "Returns the structured record, aliases, linked documents and relation graph (1-2 hops) of "
            "a Metron CSK scientific entity (ALG/MET/VAR/PAR/OPR/DIAG/TRF)."
        ),
        args_model=_KnowledgeEntityArgs,
        handler=lambda args: _wrap_call(client.get_entity_graph_context, args),
        stage="knowledge",
        read_only=True,
        tags=("knowledge", "graph", "entities"),
        run_on_main_thread=False,
    )

    registry.register_tool(
        name="knowledge_get_document_section",
        description=(
            "Returns the Markdown content, complete or filtered by anchor {#...}, of a DOC-xxxxxx "
            "scientific document stored in Metron CSK."
        ),
        args_model=_KnowledgeDocumentArgs,
        handler=lambda args: _wrap_call(client.get_document_section_by_anchor, args),
        stage="knowledge",
        read_only=True,
        tags=("knowledge", "documents", "sections"),
        run_on_main_thread=False,
    )

    registry.register_tool(
        name="knowledge_get_ui_help",
        description=(
            "Resolves Qt panels and controls of the application to their associated scientific entities "
            "and documentation anchors in Metron CSK."
        ),
        args_model=_KnowledgeUiHelpArgs,
        handler=lambda args: _wrap_call(client.get_ui_control_documentation, args),
        stage="knowledge",
        read_only=True,
        tags=("knowledge", "ui", "help"),
        run_on_main_thread=False,
    )

    registry.register_tool(
        name="knowledge_recommend_protocol",
        description=(
            "Recommends executable PRT-* protocols in Metron CSK by evaluating deterministic 3-state "
            "preconditions against the observed conditions."
        ),
        args_model=_KnowledgeRecommendProtocolArgs,
        handler=lambda args: _wrap_call(client.recommend_protocol, args),
        stage="knowledge",
        read_only=True,
        tags=("knowledge", "protocols", "csk"),
        run_on_main_thread=False,
    )

    registry.register_tool(
        name="knowledge_validate_plan",
        description=(
            "Deterministically validates an ExecutionPlan JSON against the CSK schema, PRT-* "
            "preconditions and the L1 catalog."
        ),
        args_model=_KnowledgeValidatePlanArgs,
        handler=lambda args: _wrap_call(client.validate_plan, args),
        stage="knowledge",
        read_only=True,
        tags=("knowledge", "validation", "csk"),
        run_on_main_thread=False,
    )

    registry.register_tool(
        name="knowledge_audit_compliance",
        description=(
            "Runs a KaaS standards audit (ISO 19264-1 / FADGI / Metamorfoze) in Metron CSK and records "
            "the W3C PROV traceability."
        ),
        args_model=_KnowledgeAuditComplianceArgs,
        handler=lambda args: _wrap_call(client.audit_compliance, args),
        stage="knowledge",
        read_only=True,
        tags=("knowledge", "compliance", "csk"),
        run_on_main_thread=False,
    )

    registry.register_tool(
        name="knowledge_infer_diagnostics",
        description=(
            "Relates observed symptoms to falsifiable DIA-* diagnostic hypotheses in Metron CSK."
        ),
        args_model=_KnowledgeInferDiagnosticsArgs,
        handler=lambda args: _wrap_call(client.infer_diagnostics, args),
        stage="knowledge",
        read_only=True,
        tags=("knowledge", "diagnostics", "csk"),
        run_on_main_thread=False,
    )
