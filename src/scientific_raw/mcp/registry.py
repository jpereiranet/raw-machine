"""Extensible declarative registry for MCP tools, resources, and prompts."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel

from scientific_raw.core.errors import ErrorCode, ScientificRawError
from scientific_raw.execution.cancellation import active_cancellation_token
from scientific_raw.execution.tasks import CHART_MEASURE, CHART_TONE, CHART_WB, PREVIEW

# Headless tasks are named after their tool; readers look for the kind.
_TASK_KINDS = {
    "render_preview": PREVIEW,
    "measure_chart_cfa": CHART_MEASURE,
    "diagnose_chart_wb": CHART_WB,
    "diagnose_chart_tone": CHART_TONE,
}


@dataclass(frozen=True, slots=True)
class ToolDefinition:
    """Metadata, JSON Schema, and handler for one MCP tool."""

    name: str
    description: str
    input_schema: dict[str, Any]
    handler: Callable[[dict[str, Any]], dict[str, Any]]
    stage: str = "general"
    read_only: bool = False
    tags: tuple[str, ...] = ()
    run_on_main_thread: bool = True

    def to_mcp_descriptor(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "inputSchema": self.input_schema,
            "annotations": {
                "readOnlyHint": self.read_only,
                "destructiveHint": False,
                "idempotentHint": self.read_only,
                "openWorldHint": False,
            },
        }


@dataclass(frozen=True, slots=True)
class ResourceDefinition:
    """Metadata and reader callable for one MCP resource URI."""

    uri: str
    name: str
    description: str
    mime_type: str
    reader: Callable[[], dict[str, Any] | str]

    def to_mcp_descriptor(self) -> dict[str, Any]:
        return {
            "uri": self.uri,
            "name": self.name,
            "description": self.description,
            "mimeType": self.mime_type,
        }


@dataclass(frozen=True, slots=True)
class PromptArgument:
    """Argument specification for an MCP prompt template."""

    name: str
    description: str
    required: bool = False

    def to_mcp_descriptor(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "required": self.required,
        }


@dataclass(frozen=True, slots=True)
class PromptDefinition:
    """Reusable scientific prompt template exposed via MCP."""

    name: str
    description: str
    arguments: tuple[PromptArgument, ...]
    renderer: Callable[[dict[str, Any]], list[dict[str, Any]]]

    def to_mcp_descriptor(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "arguments": [arg.to_mcp_descriptor() for arg in self.arguments],
        }


def schema_from_pydantic(model_cls: type[BaseModel]) -> dict[str, Any]:
    """Generate clean MCP-compatible JSON Schema from a Pydantic v2 BaseModel."""
    raw = model_cls.model_json_schema()
    schema: dict[str, Any] = {
        "type": "object",
        "properties": raw.get("properties", {}),
        "additionalProperties": False,
    }
    if "required" in raw:
        schema["required"] = raw["required"]
    if "$defs" in raw:
        schema["$defs"] = raw["$defs"]
    return schema


@dataclass(slots=True)
class McpCapabilityRegistry:
    """Composable registry exposing tools, resources, and prompts to MCP transports."""

    _tools: dict[str, ToolDefinition] = field(default_factory=dict)
    _resources: dict[str, ResourceDefinition] = field(default_factory=dict)
    _prompts: dict[str, PromptDefinition] = field(default_factory=dict)
    busy_snapshot: Callable[[], dict[str, Any]] | None = None
    headless_tasks: Any = None

    def register_tool(
        self,
        *,
        name: str,
        description: str,
        handler: Callable[[dict[str, Any]], dict[str, Any]],
        args_model: type[BaseModel] | None = None,
        input_schema: dict[str, Any] | None = None,
        stage: str = "general",
        read_only: bool = False,
        tags: tuple[str, ...] = (),
        run_on_main_thread: bool = True,
    ) -> ToolDefinition:
        target_fn: Callable[[dict[str, Any]], dict[str, Any]]
        if args_model is not None:
            resolved_schema = schema_from_pydantic(args_model)

            def _validated_handler(raw_args: dict[str, Any]) -> dict[str, Any]:
                parsed = args_model.model_validate(raw_args or {})
                return handler(parsed.model_dump(exclude_none=True))

            target_fn = _validated_handler
        else:
            resolved_schema = input_schema or {
                "type": "object",
                "properties": {},
                "additionalProperties": False,
            }
            target_fn = handler

        tool_def = ToolDefinition(
            name=name,
            description=description,
            input_schema=resolved_schema,
            handler=target_fn,
            stage=stage,
            read_only=read_only,
            tags=tags,
            run_on_main_thread=run_on_main_thread,
        )
        self._tools[name] = tool_def
        return tool_def

    def register_resource(
        self,
        *,
        uri: str,
        name: str,
        description: str,
        reader: Callable[[], dict[str, Any] | str],
        mime_type: str = "application/json",
    ) -> ResourceDefinition:
        res_def = ResourceDefinition(
            uri=uri,
            name=name,
            description=description,
            mime_type=mime_type,
            reader=reader,
        )
        self._resources[uri] = res_def
        return res_def

    def register_prompt(
        self,
        *,
        name: str,
        description: str,
        renderer: Callable[[dict[str, Any]], list[dict[str, Any]]],
        arguments: tuple[PromptArgument, ...] = (),
    ) -> PromptDefinition:
        prompt_def = PromptDefinition(
            name=name,
            description=description,
            arguments=arguments,
            renderer=renderer,
        )
        self._prompts[name] = prompt_def
        return prompt_def

    def list_tools(self) -> list[dict[str, Any]]:
        return [self._tools[k].to_mcp_descriptor() for k in sorted(self._tools)]

    def export_capability_manifest(
        self,
        *,
        app_id: str = "scientific_raw",
        app_version: str = "0.1.0",
        tool_targets: Mapping[str, tuple[str, str | None]] | None = None,
        ui_catalog: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Export an application capability manifest compatible with Metron CSK v2."""
        tools_payload: list[dict[str, Any]] = []
        known_ui_ids: set[str] = (
            {str(elem["ui_id"]) for elem in ui_catalog.get("elements", [])}
            if ui_catalog is not None
            else set()
        )
        for name in sorted(self._tools):
            tool = self._tools[name]
            target = tool_targets.get(name) if tool_targets is not None else None
            ui_ids: list[str] = []
            if target is not None and target[1]:
                candidate_id = target[1]
                if not known_ui_ids or candidate_id in known_ui_ids:
                    ui_ids = [candidate_id]
                elif f"{candidate_id}.tooltip" in known_ui_ids:
                    ui_ids = [f"{candidate_id}.tooltip"]
                elif f"highlighter.{candidate_id}" in known_ui_ids:
                    ui_ids = [f"highlighter.{candidate_id}"]
            tools_payload.append(
                {
                    "tool_name": tool.name,
                    "description": tool.description,
                    "stage": tool.stage,
                    "read_only": tool.read_only,
                    "autonomy": "read_only" if tool.read_only else "reversible",
                    "idempotent": tool.read_only,
                    "input_schema": tool.input_schema,
                    "output_schema": {"type": "object"},
                    "reads_writes": [],
                    "outputs": [],
                    "errors": [],
                    "tags": list(tool.tags),
                    "ui_element_ids": ui_ids,
                }
            )
        canonical_tools = [
            {
                "tool_name": str(t["tool_name"]),
                "read_only": bool(t["read_only"]),
                "autonomy": str(t["autonomy"]),
                "idempotent": bool(t["idempotent"]),
                "input_schema": t["input_schema"],
                "output_schema": t["output_schema"],
                "reads_writes": t["reads_writes"],
                "outputs": t["outputs"],
                "errors": t["errors"],
            }
            for t in tools_payload
        ]
        canonical = json.dumps(
            canonical_tools, sort_keys=True, separators=(",", ":"), ensure_ascii=False
        )
        capability_digest = f"sha256:{hashlib.sha256(canonical.encode('utf-8')).hexdigest()}"
        manifest: dict[str, Any] = {
            "schema_version": "1.0",
            "app_id": app_id,
            "app_version": app_version,
            "capability_digest": capability_digest,
            "tools": tools_payload,
        }
        if ui_catalog is not None:
            manifest["ui_catalog"] = ui_catalog
        return manifest

    def get_tool(self, name: str) -> ToolDefinition:
        if name not in self._tools:
            raise KeyError(f"Unknown MCP tool '{name}'.")
        return self._tools[name]

    def call_tool(self, name: str, arguments: dict[str, Any] | None = None) -> dict[str, Any]:
        tool = self.get_tool(name)
        exempt = name in {
            "cancel_noise_chart",
            "cancel_export_noise",
            "cancel_task",
            "start_batch_job",
            "cancel_batch_job",
        }
        heavy_read = name in {
            "inspect_raw",
            "validate_calibration",
            "analyze_lca",
            "list_lens_profiles",
            "update_camera_data",
            "audit_capture_conditions",
            "measure_preview_point",
        }
        active = self.busy_snapshot() if self.busy_snapshot else None
        ui_change = name in {"select_gui_tab", "highlight_ui_elements", "clear_ui_highlights"}
        if active and (not tool.read_only or ui_change or heavy_read) and not exempt:
            from scientific_raw.mcp.exceptions import ScientificRawMcpError

            raise ScientificRawMcpError(
                "A task is in progress; wait for it to finish.",
                code="TASK_BUSY",
                stage=tool.stage,
                details={"active": active},
            )
        if (
            self.headless_tasks is None
            or (tool.read_only and not heavy_read)
            or exempt
            or name == "evaluate_noise_chart"
        ):
            return tool.handler(dict(arguments or {}))
        task_id = self.headless_tasks.begin(name, origin="mcp", kind=_TASK_KINDS.get(name))
        if task_id is None:
            from scientific_raw.mcp.exceptions import ScientificRawMcpError

            raise ScientificRawMcpError(
                "A task is in progress; wait for it to finish.",
                code="TASK_BUSY",
                stage=tool.stage,
                details={"active": self.headless_tasks.snapshot()["active"]},
            )
        try:
            with active_cancellation_token(self.headless_tasks.token(task_id)):
                result = tool.handler(dict(arguments or {}))
        except BaseException as exc:
            cancelled = isinstance(exc, ScientificRawError) and exc.code == ErrorCode.CANCELLED
            self.headless_tasks.finish(
                task_id,
                status="cancelled" if cancelled else None,
                error=str(exc),
            )
            raise
        self.headless_tasks.finish(task_id)
        return result

    def list_resources(self) -> list[dict[str, Any]]:
        return [self._resources[k].to_mcp_descriptor() for k in sorted(self._resources)]

    def read_resource(self, uri: str) -> tuple[str, dict[str, Any] | str]:
        if uri not in self._resources:
            raise KeyError(f"Unknown MCP resource '{uri}'.")
        res = self._resources[uri]
        return res.mime_type, res.reader()

    def list_prompts(self) -> list[dict[str, Any]]:
        return [self._prompts[k].to_mcp_descriptor() for k in sorted(self._prompts)]

    def get_prompt_messages(
        self,
        name: str,
        arguments: dict[str, Any] | None = None,
    ) -> tuple[str, list[dict[str, Any]]]:
        if name not in self._prompts:
            raise KeyError(f"Unknown MCP prompt '{name}'.")
        prompt = self._prompts[name]
        return prompt.description, prompt.renderer(dict(arguments or {}))
