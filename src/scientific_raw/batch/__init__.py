"""Decoupled batch processing engine, schemas, and pre-flight auditor."""

from scientific_raw.batch.manager import BatchJobManager
from scientific_raw.batch.runner import (
    BatchRunner,
    audit_batch,
    discover_raw_files,
    load_and_validate_batch_recipe,
    run_batch,
)
from scientific_raw.batch.schemas import (
    DEFAULT_RAW_EXTENSIONS,
    BatchAuditItem,
    BatchAuditReport,
    BatchExecutionSpec,
    BatchInputSpec,
    BatchJobSpec,
    BatchManifest,
    BatchManifestEntry,
    BatchOutputSpec,
    BatchPolicySpec,
    BatchProgressSnapshot,
    BatchProxySpec,
    BatchResampleSpec,
    parse_batch_job_spec_json,
)

__all__ = [
    "DEFAULT_RAW_EXTENSIONS",
    "BatchAuditItem",
    "BatchAuditReport",
    "BatchExecutionSpec",
    "BatchInputSpec",
    "BatchJobManager",
    "BatchJobSpec",
    "BatchManifest",
    "BatchManifestEntry",
    "BatchOutputSpec",
    "BatchPolicySpec",
    "BatchProgressSnapshot",
    "BatchProxySpec",
    "BatchResampleSpec",
    "BatchRunner",
    "audit_batch",
    "discover_raw_files",
    "load_and_validate_batch_recipe",
    "parse_batch_job_spec_json",
    "run_batch",
]
