"""Domain exceptions for Metron CSK Knowledge DB authentication and remote MCP access."""

from __future__ import annotations

from typing import Any

from scientific_raw.core.errors import ErrorCode, ScientificRawError


class KnowledgeAuthError(ScientificRawError):
    """Raised when Knowledge DB authentication or remote query authorization fails."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "KNOWLEDGE_AUTH_ERROR",
        status_code: int | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(ErrorCode.KNOWLEDGE_AUTH_ERROR, message, details=details)
        self.auth_code = code
        self.status_code = status_code

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "error_code": self.auth_code,
            "message": self.message,
            "details": dict(self.details),
        }
        if self.status_code is not None:
            payload["status_code"] = self.status_code
        return payload
