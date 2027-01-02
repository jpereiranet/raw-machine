"""Results of the session as the process evidence records them (``session.result``).

A result says what came out and what it was computed from; the report draws its data flow from them.
Everything is read from what the session holds: nothing is computed again.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import numpy as np

from metron_evidence import EvidenceRecorder, Severity
from metron_evidence.recorder import file_digest

Result = dict[str, Any]


def _result(
    name: str,
    headline: Sequence[tuple[str, Any]],
    values: Mapping[str, Any],
    derived_from: Sequence[str],
    tables: Sequence[Result] = (),
) -> Result:
    return {
        "name": name,
        "headline": [list(item) for item in headline if item[1] is not None],
        "values": {key: value for key, value in values.items() if value is not None},
        "tables": list(tables),
        "derived_from": list(derived_from),
    }


def capture(inspection: Any, files: Mapping[str, str]) -> Result:
    geometry = inspection.geometry.model_dump(mode="json")
    metadata = inspection.capture.model_dump(mode="json", exclude_none=True)
    camera = " ".join(filter(None, (inspection.camera_make, inspection.camera_model)))
    values = {
        "capture.file_name": inspection.file_name,
        "capture.camera": camera or None,
        "capture.cfa_pattern": inspection.cfa_pattern_string,
        "capture.raw_type": inspection.raw_type,
        **{f"capture.{k}": v for k, v in metadata.items() if isinstance(v, (str, int, float))},
        **{f"capture.{k}": v for k, v in geometry.items() if isinstance(v, (int, float))},
    }
    headline = [
        ("File", inspection.file_name),
        ("Camera", camera or None),
        ("CFA", inspection.cfa_pattern_string),
    ]
    return _result(inspection.file_name, headline, values, _files(files, "raw_path"))


def calibration(resolution: Any, files: Mapping[str, str]) -> Result:
    checks = [[c.id, c.status, c.reason] for c in resolution.checks]
    skipped = [[d.id, d.policy, d.reason] for d in resolution.skipped_corrections]
    tables = []
    if checks:
        tables.append({"name": "checks", "columns": ["check", "status", "reason"], "rows": checks})
    if skipped:
        tables.append(
            {
                "name": "skipped corrections",
                "columns": ["correction", "policy", "reason"],
                "rows": skipped,
            }
        )
    values = {
        "calibration.source": resolution.profile_source,
        "calibration.binding": resolution.binding_status,
        "calibration.integrity": resolution.binary_integrity,
        "calibration.manifest_id": resolution.manifest_id,
        "calibration.authorized_corrections": ", ".join(resolution.authorized_corrections),
    }
    headline = [
        ("Source", resolution.profile_source),
        ("Binding", resolution.binding_status),
        ("Integrity", resolution.binary_integrity),
    ]
    sources = ["capture", *_files(files, "manifest_path", "profile_path")]
    return _result("", headline, values, sources, tables)


def chart(measurements: Sequence[tuple[str, Any, Mapping[str, Any]]]) -> Result:
    """Colour of each patch and, when there is a reference, its ΔE00."""
    rows = []
    differences = []
    for patch, _, color in measurements:
        rgb = color.get("rgb")
        lab = color.get("lab")
        delta = color.get("delta_e")
        if delta is not None:
            differences.append(float(delta))
        rows.append(
            [
                patch,
                *([float(v) for v in rgb] if rgb is not None else [None] * 3),
                *([float(v) for v in lab] if lab is not None else [None] * 3),
                float(delta) if delta is not None else None,
            ]
        )
    values: dict[str, Any] = {"target.patches": len(rows)}
    if differences:
        values |= {
            "validation.delta_e00.mean": float(np.mean(differences)),
            "validation.delta_e00.median": float(np.median(differences)),
            "validation.delta_e00.p95": float(np.percentile(differences, 95)),
            "validation.delta_e00.max": float(np.max(differences)),
        }
    headline = [
        ("Patches", len(rows)),
        ("ΔE00 mean", values.get("validation.delta_e00.mean")),
        ("ΔE00 max", values.get("validation.delta_e00.max")),
    ]
    table = {"name": "patches", "columns": ["patch", "R", "G", "B", "L*", "a*", "b*", "ΔE00"]}
    name = f"{len(rows)} patches"
    return _result(name, headline, values, ["capture", "calibration"], [{**table, "rows": rows}])


def noise(analysis: Mapping[str, Any]) -> Result:
    model = analysis.get("model")
    values = {
        "noise.status": analysis.get("status"),
        "noise.source": analysis.get("source"),
        "noise.model": json.dumps(model, default=str) if model else None,
    }
    headline = [("Source", analysis.get("source")), ("Status", analysis.get("status"))]
    return _result("", headline, values, ["capture"])


def export(
    report: Mapping[str, Any], context: Mapping[str, Any], files: Mapping[str, str]
) -> Result | None:
    output = Path(str(context.get("output_path") or ""))
    try:
        size, digest = file_digest(output)
    except OSError:
        return None
    steps = report.get("steps") or []
    table = {
        "name": "processing steps",
        "columns": ["step", "operator", "version", "output", "ms"],
        "rows": [
            [
                s.get("step_id"),
                s.get("operator_id"),
                s.get("version"),
                s.get("output_domain"),
                float(s.get("duration_ms") or 0.0),
            ]
            for s in steps
        ],
    }
    parameters = {
        f"export.{s.get('step_id')}.parameters": json.dumps(s.get("resolved_params"), default=str)
        for s in steps
    }
    color_space = next(
        (
            s["resolved_params"].get("color_space")
            for s in steps
            if "color_space" in (s.get("resolved_params") or {})
        ),
        None,
    )
    values = {
        "export.file_name": output.name,
        "export.sha256": digest,
        "export.size_bytes": size,
        "export.color_space": color_space,
        "export.recipe_sha256": report.get("recipe_sha256"),
        **parameters,
    }
    headline = [
        ("File", output.name),
        ("Colour space", color_space),
        ("Steps", len(steps)),
        ("SHA-256", f"{digest[:16]}…"),
    ]
    sources = ["capture", "calibration", *_files(files, "raw_path")]
    return _result(output.name, headline, values, sources, [table])


def _files(files: Mapping[str, str], *attributes: str) -> list[str]:
    return [f"file:{files[a]}" for a in attributes if a in files]


class ResultWriter:
    """Writes the results that are new or changed, each as a numbered version."""

    def __init__(self) -> None:
        self._run: str = ""
        self._versions: dict[str, str] = {}
        self._written: dict[str, Result] = {}

    def write(self, recorder: EvidenceRecorder, kind: str, result: Result | None) -> None:
        if recorder.run_id != self._run:
            self._run = recorder.run_id
            self._versions, self._written = {}, {}
        if result is None or self._written.get(kind) == result:
            return
        self._written[kind] = result
        number = int(self._versions.get(kind, "#0").rsplit("#", 1)[1]) + 1
        # Earlier results are referred to by the version in force when this one was computed.
        sources = [
            source if source.startswith("file:") else self._versions[source]
            for source in result["derived_from"]
            if source.startswith("file:") or source in self._versions
        ]
        identifier = self._versions[kind] = f"{kind}#{number}"
        title = f"{kind.replace('_', ' ').capitalize()} {result['name']}".strip()
        summary = ", ".join(f"{label} {value}" for label, value in result["headline"])
        recorder.log(
            "session.result",
            Severity.INFO,
            f"{title}: {summary}." if summary else f"{title}.",
            attributes={"metron.result.id": identifier},
            documents={
                "metron.result.data": {
                    **result,
                    "id": identifier,
                    "kind": kind,
                    "derived_from": sources,
                }
            },
        )
