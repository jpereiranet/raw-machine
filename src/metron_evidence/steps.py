"""Rebuild the steps of a run from its records: what ran, on what, and what came out.

Shared by the package metadata and the readable report, so that both tell the same story. A
``session.result`` record carries one result as JSON in ``metron.result.data``; it belongs to the
operation that was open when it was written.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from metron_evidence.otlp import Severity
from metron_evidence.reader import Record

RESULT_SUFFIX = ".session.result"


@dataclass
class Step:
    """One operation, one manual decision, or a result nothing else accounts for."""

    number: int
    name: str
    start_ns: int
    end_ns: int | None = None
    outcome: str = ""
    decision: bool = False
    block: str = ""
    parameters: dict[str, Any] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    results: list[dict[str, Any]] = field(default_factory=list)


def result_data(record: Record) -> dict[str, Any] | None:
    if not record.event_name.endswith(RESULT_SUFFIX):
        return None
    try:
        data = json.loads(str(record.attributes["metron.result.data"]))
    except (KeyError, ValueError):
        return None
    if not isinstance(data, dict) or "id" not in data:
        return None
    data["title"] = record.body.split(":", 1)[0].rstrip(".")
    data["time_ns"] = record.time_unix_nano
    return data


def build_steps(records: Sequence[Record]) -> list[Step]:
    steps: list[Step] = []
    by_trace: dict[str, Step] = {}
    open_steps: list[Step] = []
    changed: dict[str, Any] = {}

    def add(name: str, record: Record, **kwargs: Any) -> Step:
        step = Step(len(steps) + 1, name, record.time_unix_nano, **kwargs)
        steps.append(step)
        return step

    for record in records:
        attributes = record.attributes
        name = record.event_name
        operation = attributes.get("metron.operation.name")
        trace = record.trace_id
        if operation and trace and name.endswith(".started"):
            parameters = {
                key.removeprefix("metron.param."): value
                for key, value in attributes.items()
                if key.startswith("metron.param.")
            }
            step = add(
                str(operation),
                record,
                outcome="running",
                block=str(attributes.get("metron.ui.block", "")),
                parameters={**changed, **parameters},
            )
            changed = {}
            by_trace[trace] = step
            open_steps.append(step)
            continue
        if trace in by_trace and name.endswith(".finished"):
            step = by_trace[trace]
            step.end_ns = record.time_unix_nano
            step.outcome = str(attributes.get("metron.operation.outcome", "success"))
            if step in open_steps:
                open_steps.remove(step)
            continue
        if name.endswith(".session.manual_action"):
            add(
                str(attributes.get("metron.param.action", "")),
                record,
                end_ns=record.time_unix_nano,
                outcome="success",
                decision=True,
            )
        elif name.endswith(".session.parameter_changed"):
            parameter = str(attributes.get("metron.param.name"))
            changed[parameter] = attributes.get("metron.param.value")
        elif data := result_data(record):
            if open_steps:
                owner = open_steps[-1]
            else:
                owner = add(
                    str(data["kind"]), record, end_ns=record.time_unix_nano, outcome="success"
                )
            owner.results.append(data)
        # The record that closes a failed operation repeats its error.
        if record.severity_number >= Severity.WARN and attributes.get("metron.category") != (
            "operation"
        ):
            alert_owner = by_trace.get(trace or "") or (
                open_steps[-1] if open_steps else (steps[-1] if steps else None)
            )
            if alert_owner is not None:
                message = str(attributes.get("exception.message") or record.body)
                target = (
                    alert_owner.errors
                    if record.severity_number >= Severity.ERROR or name.endswith(".exception")
                    else alert_owner.warnings
                )
                target.append(message)
    return steps


def latest_results(records: Sequence[Record]) -> list[dict[str, Any]]:
    """The last version of each result, in the order first produced.

    ``derived_from`` entries are rewritten to point at the versions kept.
    """
    found: dict[str, dict[str, Any]] = {}
    for record in records:
        if data := result_data(record):
            key = data["id"].rsplit("#", 1)[0]
            data["version"] = int(data["id"].rsplit("#", 1)[1])
            found[key] = data
    for data in found.values():
        data["sources"] = [
            source if source.startswith("file:") else found[source.rsplit("#", 1)[0]]["id"]
            for source in data["derived_from"]
            if source.startswith("file:") or source.rsplit("#", 1)[0] in found
        ]
    return list(found.values())
