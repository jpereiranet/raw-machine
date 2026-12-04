"""Operator contracts and runtime registry."""

from scientific_raw.registry.contracts import (
    ExecutionPlan,
    OperatorDescriptor,
    OperatorResult,
    ProcessingOperator,
    ValidationReport,
    validate_operator_contract,
)
from scientific_raw.registry.registry import IdentityAuditOperator, OperatorRegistry

__all__ = [
    "ExecutionPlan",
    "IdentityAuditOperator",
    "OperatorDescriptor",
    "OperatorRegistry",
    "OperatorResult",
    "ProcessingOperator",
    "ValidationReport",
    "validate_operator_contract",
]
