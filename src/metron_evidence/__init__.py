"""Process evidence for Metron tools: OpenTelemetry JSON Lines packaged as an RO-Crate.

Standard library only and no dependency on any tool, so that every tool can share it. Qt is needed
only by the optional ``metron_evidence.qt``.
Specification: ``docs/specifications/ESPEC_EVIDENCIA_DE_PROCESO_OTEL_ROCRATE.md``.

camera-calibrations is the upstream; other tools hold a copy made by
``tools/sync_metron_evidence.py``.
Raise ``__version__`` with any change that reaches them.
"""

from metron_evidence.capture import GlobalCapture, RunSession
from metron_evidence.crate import seal, verify_package, write_package
from metron_evidence.otlp import SPEC_VERSION, Severity
from metron_evidence.reader import Record, check_sequence, parse_console
from metron_evidence.recorder import EvidenceRecorder, Operation
from metron_evidence.redaction import Redactor

__version__ = "1.0.1"

__all__ = [
    "SPEC_VERSION",
    "EvidenceRecorder",
    "GlobalCapture",
    "Operation",
    "Record",
    "Redactor",
    "RunSession",
    "Severity",
    "check_sequence",
    "parse_console",
    "seal",
    "verify_package",
    "write_package",
]
