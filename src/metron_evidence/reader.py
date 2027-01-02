"""Read an evidence file back and check the rules that span several lines."""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from metron_evidence.otlp import attribute_map

RUN_STARTED = "metron.run.started"
RUN_ENDED = "metron.run.ended"


@dataclass(frozen=True, slots=True)
class Record:
    """One record, as listeners (the console view) and readers receive it."""

    time_unix_nano: int
    severity_number: int
    severity_text: str
    event_name: str
    body: str
    attributes: dict[str, Any]
    trace_id: str | None = None

    @classmethod
    def from_otlp(cls, record: dict[str, Any]) -> Record:
        return cls(
            time_unix_nano=int(record["timeUnixNano"]),
            severity_number=int(record["severityNumber"]),
            severity_text=str(record["severityText"]),
            event_name=str(record["eventName"]),
            body=str(record["body"]["stringValue"]),
            attributes=attribute_map(record["attributes"]),
            trace_id=record.get("traceId"),
        )


def parse_console(data: bytes) -> tuple[list[Record], dict[str, Any], list[str]]:
    """Return the records, the resource attributes and the unreadable lines of a ``.jsonl`` file."""
    records: list[Record] = []
    resource: dict[str, Any] = {}
    problems: list[str] = []
    for number, line in enumerate(data.split(b"\n"), start=1):
        if not line:
            continue
        try:
            block = json.loads(line.decode("utf-8"))["resourceLogs"][0]
            record = Record.from_otlp(block["scopeLogs"][0]["logRecords"][0])
            resource = resource or attribute_map(block["resource"]["attributes"])
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            problems.append(f"line {number} is not a valid record ({type(exc).__name__})")
            continue
        records.append(record)
    return records, resource, problems


def check_sequence(records: Sequence[Record]) -> list[str]:
    """Check sequence numbers, run identity, run boundaries and operation closure."""
    if not records:
        return ["the file holds no records"]
    problems: list[str] = []
    sequence = [r.attributes.get("metron.record.seq") for r in records]
    if sequence != list(range(1, len(records) + 1)):
        problems.append("metron.record.seq is not contiguous from 1")
    if len({r.attributes.get("metron.run.id") for r in records}) != 1:
        problems.append("the file mixes several metron.run.id values")
    if records[0].event_name != RUN_STARTED:
        problems.append(f"the first record is not {RUN_STARTED}")
    if records[-1].event_name != RUN_ENDED:
        problems.append(f"the run has no final {RUN_ENDED}")
    open_operations: dict[str, str] = {}
    for record in records:
        name = record.attributes.get("metron.operation.name")
        if name is None or record.trace_id is None:
            continue
        if record.event_name.endswith(".started"):
            open_operations[record.trace_id] = name
        elif record.event_name.endswith(".finished"):
            open_operations.pop(record.trace_id, None)
    problems.extend(f"operation '{name}' never finished" for name in open_operations.values())
    return problems
