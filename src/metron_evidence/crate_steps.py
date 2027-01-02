"""Describe every step and result in the RO-Crate graph, following Process Run Crate 0.6.

Each step is a ``CreateAction`` (a manual decision, an ``ActivateAction``) with its tool, its
parameters, what it used (``object``) and what it produced (``result``). Each result is a file in
the crate, so the data flow is the sharing of one entity between two actions.
"""

from __future__ import annotations

import csv
import hashlib
import json
import re
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import quote

from metron_evidence.reader import Record
from metron_evidence.steps import build_steps

_STATUS = "http://schema.org/{}ActionStatus"


def _iso(unix_nano: int) -> str:
    moment = datetime.fromtimestamp(unix_nano / 1e9, tz=UTC)
    return moment.isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _safe(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", text).strip("_") or "item"


def _file(root: Path, relative: str, name: str, media_type: str) -> dict[str, Any]:
    content = (root / relative).read_bytes()
    return {
        "@id": quote(relative),
        "@type": "File",
        "name": name,
        "encodingFormat": media_type,
        "contentSize": str(len(content)),
        "sha256": hashlib.sha256(content).hexdigest(),
    }


def _value(identifier: str, name: str, value: Any) -> dict[str, Any]:
    if not isinstance(value, (str, int, float, bool)):
        value = json.dumps(value, ensure_ascii=False)
    return {"@id": identifier, "@type": "PropertyValue", "name": name, "value": value}


def add_steps(root: Path, graph: list[dict[str, Any]], records: Sequence[Record]) -> None:
    """Add steps, tools, parameters and results to ``graph``; write the results under ``root``."""
    steps = build_steps(records)
    if not steps:
        return
    dataset = next(entity for entity in graph if entity["@id"] == "./")
    agent = next((e for e in graph if e.get("@type") == "Person"), None)
    entities = {entity["@id"]: entity for entity in graph}
    # Input files are already described: results refer to them by their digest.
    by_digest = {
        entity["sha256"]: entity["@id"]
        for entity in graph
        if "sha256" in entity and entity["@id"] != "console.jsonl"
    }
    results: dict[str, str] = {}
    tools: dict[str, dict[str, Any]] = {}
    actions: list[dict[str, Any]] = []
    parts: list[str] = []
    extra: list[dict[str, Any]] = []

    for step in steps:
        action: dict[str, Any] = {
            "@id": f"#step-{step.number}",
            "@type": "ActivateAction" if step.decision else "CreateAction",
            "name": step.name,
            "position": step.number,
            "startTime": _iso(step.start_ns),
        }
        if step.end_ns is not None:
            action["endTime"] = _iso(step.end_ns)
        status = {"success": "Completed", "failure": "Failed", "cancelled": "Failed"}.get(
            step.outcome
        )
        if status:
            action["actionStatus"] = {"@id": _STATUS.format(status)}
        if status == "Failed":
            action["error"] = "; ".join(step.errors) or f"The step ended as {step.outcome}."
        notes = [f"Warning: {text}" for text in step.warnings]
        if status != "Failed":
            notes += [f"Error: {text}" for text in step.errors]
        if notes:
            action["description"] = " | ".join(notes)
        if agent is not None:
            action["agent"] = {"@id": agent["@id"]}

        tool = f"#tool-{_safe(step.name)}"
        tools.setdefault(
            tool,
            {
                "@id": tool,
                "@type": "SoftwareApplication",
                "name": step.name,
                "isPartOf": {"@id": "#software"},
                "version": entities["#software"]["version"],
                "url": f"{entities['#software']['url']}:{tool.removeprefix('#tool-')}",
            },
        )
        action["instrument"] = {"@id": tool}

        used: list[str] = []
        produced: list[str] = []
        for position, (name, value) in enumerate(step.parameters.items(), 1):
            identifier = f"#param-{step.number}-{position}"
            extra.append(_value(identifier, name, value))
            used.append(identifier)
        for result in step.results:
            stem = f"results/{_safe(result['id'])}"
            (root / "results").mkdir(exist_ok=True)
            relative = f"{stem}.json"
            document = {k: v for k, v in result.items() if k not in ("time_ns",)}
            (root / relative).write_text(
                json.dumps(document, indent=2, ensure_ascii=False), encoding="utf-8"
            )
            entity = _file(root, relative, result["title"], "application/json")
            entity["about"] = []
            for position, (name, value) in enumerate(result["values"].items(), 1):
                identifier = f"#value-{_safe(result['id'])}-{position}"
                extra.append(_value(identifier, name, value))
                produced.append(identifier)
                entity["about"].append({"@id": identifier})
            extra.append(entity)
            results[result["id"]] = entity["@id"]
            produced.append(entity["@id"])
            parts.append(entity["@id"])
            for source in result["derived_from"]:
                kind, _, digest = source.partition(":")
                reference = by_digest.get(digest) if kind == "file" else results.get(source)
                if reference and reference not in used:
                    used.append(reference)
            for number, table in enumerate(result["tables"], 1):
                relative = f"{stem}-table{number}.csv"
                with (root / relative).open("w", encoding="utf-8", newline="") as handle:
                    writer = csv.writer(handle)
                    writer.writerow(table["columns"])
                    writer.writerows(table["rows"])
                sheet = _file(root, relative, f"{result['title']}: {table['name']}", "text/csv")
                extra.append(sheet)
                produced.append(sheet["@id"])
                parts.append(sheet["@id"])
        if used:
            action["object"] = [{"@id": identifier} for identifier in used]
        if produced:
            action["result"] = [{"@id": identifier} for identifier in produced]
        actions.append(action)

    graph.extend([*tools.values(), *actions, *extra])
    dataset["hasPart"].extend({"@id": part} for part in parts)
    mentioned = dataset["mentions"]
    dataset["mentions"] = [mentioned, *({"@id": a["@id"]} for a in actions)]
