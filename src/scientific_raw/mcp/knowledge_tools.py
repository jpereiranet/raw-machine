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
        description="Consulta científica o término técnico (ES/EN, IDs ALG/MET/VAR/DOC, DNG/DCP).",
    )
    query_language: Literal["auto", "es", "en"] = Field(
        default="auto",
        description="Idioma de la consulta ('auto', 'es' o 'en').",
    )
    queries: list[str] | None = Field(
        default=None,
        max_length=4,
        description="Lista opcional de hasta 4 variantes bilingües o reformulaciones.",
    )
    limit: int = Field(
        default=8,
        ge=1,
        le=25,
        description="Número máximo de resultados a devolver.",
    )
    channel: Literal["staging", "production"] | None = Field(
        default=None,
        description=(
            "Canal de publicación ('staging' o 'production'). Por defecto usa el del usuario."
        ),
    )


class _KnowledgeEntityArgs(BaseModel):
    entity_id: str = Field(
        min_length=3,
        max_length=32,
        description=(
            "Identificador canónico de la entidad (p. ej. 'ALG-000001', 'MET-000002', "
            "'OPR-000015')."
        ),
    )
    hops: int = Field(
        default=1,
        ge=1,
        le=2,
        description="Profundidad de relaciones en el grafo científico (1 o 2 saltos).",
    )
    channel: Literal["staging", "production"] | None = Field(
        default=None,
        description="Canal de publicación ('staging' o 'production').",
    )


class _KnowledgeDocumentArgs(BaseModel):
    document_id: str = Field(
        min_length=3,
        max_length=32,
        description="Identificador del documento SSR (p. ej. 'DOC-000014', 'DOC-000172').",
    )
    anchor: str | None = Field(
        default=None,
        description="Ancla de sección opcional {#...} sin incluir '#'.",
    )
    language: Literal["es", "en"] | None = Field(
        default=None,
        description="Idioma opcional del documento ('es' o 'en').",
    )
    channel: Literal["staging", "production"] | None = Field(
        default=None,
        description="Canal de publicación ('staging' o 'production').",
    )


class _KnowledgeUiHelpArgs(BaseModel):
    panel_id: str = Field(
        min_length=1,
        max_length=120,
        description="Identificador del panel o sección Qt (p. ej. 'input_calibration', 'color_wb').",
    )
    widget_name: str | None = Field(
        default=None,
        description="Nombre opcional del widget específico dentro del panel.",
    )
    app_id: str = Field(
        default="scientific_raw",
        description="Identificador de aplicación registrado en Metron CSK.",
    )
    channel: Literal["staging", "production"] | None = Field(
        default=None,
        description="Canal de publicación ('staging' o 'production').",
    )


class _KnowledgeRecommendProtocolArgs(BaseModel):
    app_id: str = Field(default="scientific_raw", description="ID de la aplicación.")
    conditions: dict[str, Any] = Field(
        default_factory=dict,
        description="Condiciones observadas (p. ej. {'raw_linear_domain': True}).",
    )
    channel: Literal["staging", "production"] | None = Field(
        default=None,
        description="Canal de publicación ('staging' o 'production').",
    )


class _KnowledgeValidatePlanArgs(BaseModel):
    plan_json: dict[str, Any] = Field(
        description="Plan de ejecución estructurado (ExecutionPlan) a validar contra Metron CSK."
    )
    channel: Literal["staging", "production"] | None = Field(
        default=None,
        description="Canal de publicación ('staging' o 'production').",
    )


class _KnowledgeAuditComplianceArgs(BaseModel):
    standard_id: str = Field(
        min_length=3,
        max_length=32,
        description="ID del paquete normativo STD-xxxxxx (p. ej. 'STD-000001').",
    )
    metrics: dict[str, Any] = Field(
        default_factory=dict,
        description="Métricas medidas (p. ej. {'de2000_mean': 1.1}).",
    )
    metadata: dict[str, Any] = Field(
        default_factory=dict,
        description="Metadatos de condición (p. ej. {'de2000_sl1': True}).",
    )
    validated_plan_hash: str | None = Field(
        default=None,
        description="Hash devuelto por knowledge_validate_plan.",
    )
    channel: Literal["staging", "production"] | None = Field(
        default=None,
        description="Canal de publicación ('staging' o 'production').",
    )


class _KnowledgeInferDiagnosticsArgs(BaseModel):
    symptoms: list[str] = Field(
        default_factory=list,
        description="Lista de síntomas observados (p. ej. ['banding', 'clipped_white']).",
    )
    channel: Literal["staging", "production"] | None = Field(
        default=None,
        description="Canal de publicación ('staging' o 'production').",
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
                "El usuario debe autenticarse en la ventana 'Agente IA (MCP) -> "
                "Autenticación Knowledge DB...' para habilitar las consultas."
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
            "Comprueba si la sesión de usuario contra la base de conocimiento científica remota "
            "(Metron CSK / Knowledge DB) está autenticada, activa y sin caducar "
            "(sin exponer credenciales ni tokens)."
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
            "Consulta la base de conocimiento científica remota (Metron CSK) para recuperar "
            "fundamentos matemáticos, modelos, métricas, diagnóstico y uso de la aplicación. "
            "Requiere sesión iniciada en 'Agente IA (MCP) -> Autenticación Knowledge DB...'."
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
            "Obtiene la ficha estructurada, alias, documentos enlazados y grafo de relaciones "
            "(1-2 saltos) de una entidad científica de Metron CSK "
            "(ALG/MET/VAR/PAR/OPR/DIAG/TRF)."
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
            "Recupera el contenido Markdown completo o filtrado por ancla {#...} de un "
            "documento científico DOC-xxxxxx almacenado en Metron CSK."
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
            "Resuelve paneles y controles Qt de la aplicación hacia sus entidades científicas "
            "asociadas y anclas de documentación en Metron CSK."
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
            "Recomienda protocolos ejecutables PRT-* en Metron CSK evaluando precondiciones "
            "deterministas de 3 estados según las condiciones observadas."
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
            "Valida de forma determinista un ExecutionPlan JSON contra el esquema CSK, "
            "precondiciones PRT-* y catálogo L1."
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
            "Ejecuta una auditoría normativa KaaS (ISO 19264-1 / FADGI / Metamorfoze) en "
            "Metron CSK y registra la trazabilidad W3C PROV."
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
            "Relaciona síntomas observados con hipótesis diagnósticas falsables DIA-* en Metron CSK."
        ),
        args_model=_KnowledgeInferDiagnosticsArgs,
        handler=lambda args: _wrap_call(client.infer_diagnostics, args),
        stage="knowledge",
        read_only=True,
        tags=("knowledge", "diagnostics", "csk"),
        run_on_main_thread=False,
    )
