"""Domain-specific exceptions for the Scientific RAW MCP control plane."""

from __future__ import annotations

from typing import Any

from scientific_raw.core.errors import ErrorCode, ScientificRawError


class ScientificRawMcpError(ScientificRawError):
    """Base error for MCP protocol, controller, precondition, or GUI bridge failures."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "MCP_ERROR",
        error_code: ErrorCode = ErrorCode.INVALID_PARAMETER,
        stage: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(error_code, message, details=details)
        self.mcp_code = code
        self.stage = stage

    def to_dict(self) -> dict[str, Any]:
        return {
            "error_code": self.mcp_code,
            "stage": self.stage,
            "message": self.message,
            "details": dict(self.details),
        }


class McpParameterError(ScientificRawMcpError):
    """Raised when an AI agent supplies an unknown or invalid parameter."""

    def __init__(
        self,
        message: str,
        *,
        stage: str | None = None,
        parameter: str | None = None,
        allowed: Any = None,
    ) -> None:
        details: dict[str, Any] = {}
        if parameter is not None:
            details["parameter"] = parameter
        if allowed is not None:
            details["allowed"] = allowed
        super().__init__(
            message,
            code="INVALID_PARAMETER",
            error_code=ErrorCode.INVALID_PARAMETER,
            stage=stage,
            details=details,
        )


class McpPreconditionError(ScientificRawMcpError):
    """Raised when a required session artifact or mode authorization is missing."""

    def __init__(
        self,
        message: str,
        *,
        stage: str,
        missing_prerequisite: str,
        error_code: ErrorCode = ErrorCode.MISSING_CALIBRATION_CONTEXT,
    ) -> None:
        super().__init__(
            message,
            code="STAGE_PRECONDITION_FAILED",
            error_code=error_code,
            stage=stage,
            details={"missing_prerequisite": missing_prerequisite},
        )


class McpBridgeConnectionError(ScientificRawMcpError):
    """Raised when a stdio bridge cannot reach a live GUI MCP server instance."""

    def __init__(self, message: str, *, endpoint: str) -> None:
        super().__init__(
            message,
            code="GUI_BRIDGE_UNAVAILABLE",
            error_code=ErrorCode.INVALID_PARAMETER,
            stage="connection",
            details={"endpoint": endpoint},
        )
