"""Stable error codes and domain exceptions for Scientific RAW."""

from __future__ import annotations

from enum import StrEnum
from typing import Any


class ErrorCode(StrEnum):
    """Stable error codes defined in SR-SPEC-OPS."""

    UNSUPPORTED_INPUT = "UNSUPPORTED_INPUT"
    DOMAIN_MISMATCH = "DOMAIN_MISMATCH"
    DECODER_STATE_UNKNOWN = "DECODER_STATE_UNKNOWN"
    PROFILE_HASH_MISMATCH = "PROFILE_HASH_MISMATCH"
    MISSING_CALIBRATION_CONTEXT = "MISSING_CALIBRATION_CONTEXT"
    INCOMPLETE_PROFILE_PAYLOAD = "INCOMPLETE_PROFILE_PAYLOAD"
    PROFILE_SEMANTIC_MISMATCH = "PROFILE_SEMANTIC_MISMATCH"
    CORRECTION_NOT_AUTHORIZED = "CORRECTION_NOT_AUTHORIZED"
    DUPLICATE_CORRECTION = "DUPLICATE_CORRECTION"
    UNSUPPORTED_PROFILE_TAG = "UNSUPPORTED_PROFILE_TAG"
    INVALID_NUMERICAL_DOMAIN = "INVALID_NUMERICAL_DOMAIN"
    INSUFFICIENT_MEMORY = "INSUFFICIENT_MEMORY"
    CANCELLED = "CANCELLED"
    UNKNOWN_PARAMETER = "UNKNOWN_PARAMETER"
    INVALID_PARAMETER = "INVALID_PARAMETER"
    OPERATOR_NOT_FOUND = "OPERATOR_NOT_FOUND"
    DUPLICATE_OPERATOR = "DUPLICATE_OPERATOR"
    KNOWLEDGE_AUTH_ERROR = "KNOWLEDGE_AUTH_ERROR"


class ScientificRawError(Exception):
    """Base exception carrying a stable ErrorCode and structured context."""

    def __init__(
        self,
        code: ErrorCode,
        message: str,
        *,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(f"[{code.value}] {message}")
        self.code = code
        self.message = message
        self.details: dict[str, Any] = details or {}
