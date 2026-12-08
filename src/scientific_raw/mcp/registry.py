"""Extensible declarative registry for MCP tools, resources, and prompts."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel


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

    def get_tool(self, name: str) -> ToolDefinition:
        if name not in self._tools:
            raise KeyError(f"Unknown MCP tool '{name}'.")
        return self._tools[name]

    def call_tool(self, name: str, arguments: dict[str, Any] | None = None) -> dict[str, Any]:
        tool = self.get_tool(name)
        return tool.handler(dict(arguments or {}))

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
