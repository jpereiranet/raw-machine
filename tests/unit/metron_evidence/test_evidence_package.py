"""RO-Crate export and verification of the process evidence package."""

from __future__ import annotations

import json
from pathlib import Path

from metron_evidence import EvidenceRecorder, Severity, seal, verify_package, write_package


def _run(tmp_path: Path) -> tuple[EvidenceRecorder, Path]:
    source = tmp_path / "chart.dng"
    source.write_bytes(b"raw bytes")
    output = tmp_path / "my profile.dcp"
    output.write_bytes(b"profile bytes")
    recorder = EvidenceRecorder(tmp_path / "runs", app="demo", app_version="1.0", commit="abc123")
    recorder.input_loaded("raw.input_loaded", source)
    with recorder.operation("profiles.export"):
        recorder.output_written("profiles.output_written", output)
    return recorder, output


def _graph(package: Path) -> dict[str, dict]:
    metadata = json.loads((package / "ro-crate-metadata.json").read_text(encoding="utf-8"))
    return {entity["@id"]: entity for entity in metadata["@graph"]}


def _action(graph: dict[str, dict]) -> dict:
    return next(e for e in graph.values() if e["@type"] == "CreateAction")


def test_package_describes_the_run_and_verifies(tmp_path: Path) -> None:
    recorder, _ = _run(tmp_path)
    recorder.end()
    package = recorder.export(tmp_path / "export", operator="Operator A")

    assert verify_package(package, expected_seal=seal(package)) == []
    graph = _graph(package)
    root = graph["./"]
    assert {"name", "description", "datePublished", "license"} <= set(root)
    assert root["conformsTo"] == {"@id": "https://w3id.org/ro/wfrun/process/0.6"}
    assert root["hasPart"] == [{"@id": "console.jsonl"}, {"@id": "outputs/my%20profile.dcp"}]
    assert "PARTIAL" not in root["description"]
    action = _action(graph)
    assert action["actionStatus"] == {"@id": "http://schema.org/CompletedActionStatus"}
    assert action["agent"] == {"@id": "#operator"}
    # The input is identified by its hash, not copied.
    assert graph[action["object"][0]["@id"]]["@type"] == "CreativeWork"
    assert not (package / "chart.dng").exists()
    assert graph["#software"]["identifier"] == "abc123"


def test_snapshot_failed_and_interrupted_runs_are_told_apart(tmp_path: Path) -> None:
    recorder, _ = _run(tmp_path)
    snapshot = recorder.export(tmp_path / "export")
    interrupted = write_package(recorder.path.read_bytes(), tmp_path / "recovered")
    recorder.end("failure", "disk full")
    failed = recorder.export(tmp_path / "export")

    assert snapshot != failed
    assert _action(_graph(snapshot))["actionStatus"]["@id"].endswith("ActiveActionStatus")
    assert _action(_graph(interrupted))["error"] == "The run was interrupted before it ended."
    assert _action(_graph(failed))["error"] == "disk full"


def test_changed_output_and_legacy_records_make_the_package_partial(tmp_path: Path) -> None:
    recorder, output = _run(tmp_path)
    output.write_bytes(b"rewritten afterwards")
    recorder.log("legacy.message", Severity.INFO, "Old text.", legacy=True)
    recorder.end()
    package = recorder.export(tmp_path / "export")

    description = _graph(package)["./"]["description"]
    assert "changed or disappeared" in description
    assert "legacy" in description
    assert not list(package.glob("outputs/*"))
    assert verify_package(package) == []


def test_tampering_is_detected(tmp_path: Path) -> None:
    recorder, _ = _run(tmp_path)
    recorder.end()
    package = recorder.export(tmp_path / "export")
    original_seal = seal(package)
    console = package / "console.jsonl"
    lines = console.read_bytes().split(b"\n")
    console.write_bytes(b"\n".join(lines[:2] + lines[3:]))
    (package / "extra.txt").write_text("x", encoding="utf-8")

    problems = verify_package(package)
    assert "console.jsonl was modified" in problems
    assert "extra.txt is not in checksums.sha256" in problems
    assert "metron.record.seq is not contiguous from 1" in problems

    # Rewriting the checksums hides the change, but not from the seal kept outside.
    checksums = package / "checksums.sha256"
    checksums.write_bytes(checksums.read_bytes().replace(b"console.jsonl", b"console.jsonl "))
    assert "the checksum list does not match the seal kept outside" in verify_package(
        package, expected_seal=original_seal
    )
