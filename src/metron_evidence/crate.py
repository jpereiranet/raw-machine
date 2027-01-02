"""RO-Crate 1.3 / Process Run Crate 0.6 packaging and verification of one recorded run."""

from __future__ import annotations

import hashlib
import json
import logging
import shutil
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import quote, unquote

from metron_evidence.crate_steps import add_steps
from metron_evidence.reader import RUN_ENDED, Record, check_sequence, parse_console

METADATA = "ro-crate-metadata.json"
CONSOLE = "console.jsonl"
CHECKSUMS = "checksums.sha256"

REPORT = "workflow.pdf"
_LOG = logging.getLogger(__name__)
_CRATE = "https://w3id.org/ro/crate/1.3"
_PROFILE = "https://w3id.org/ro/wfrun/process/0.6"
_STATUS = "http://schema.org/{}ActionStatus"


@dataclass(frozen=True, slots=True)
class ReportContext:
    """What a readable report of the run is drawn from."""

    records: list[Record]
    resource: dict[str, Any]
    description: str
    console_sha256: str


# Draws a PDF; supplied by the caller, so that the package stays free of drawing libraries.
Report = Callable[[ReportContext], bytes]


def _add_report(
    root: Path, graph: list[dict[str, Any]], report: Report, context: ReportContext
) -> None:
    """Draw the report into the crate; one that fails is declared and never stops the export."""
    dataset = next(entity for entity in graph if entity["@id"] == "./")
    try:
        content = report(context)
        (root / REPORT).write_bytes(content)
    except Exception:  # noqa: BLE001 - the evidence matters more than its drawing
        _LOG.warning("The workflow report could not be drawn", exc_info=True)
        dataset["description"] += " The workflow report could not be drawn."
        return
    entity = _file_entity(root, REPORT, "Process workflow", "application/pdf")
    mentions = dataset["mentions"]
    entity["about"] = dict(mentions[0] if isinstance(mentions, list) else mentions)
    graph.append(entity)
    dataset["hasPart"].append({"@id": entity["@id"]})


def _iso(unix_nano: int) -> str:
    moment = datetime.fromtimestamp(unix_nano / 1e9, tz=UTC)
    return moment.isoformat(timespec="milliseconds")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def _file_entity(root: Path, relative: str, name: str, media_type: str) -> dict[str, Any]:
    path = root / relative
    return {
        "@id": quote(relative),
        "@type": "File",
        "name": name,
        "encodingFormat": media_type,
        "contentSize": str(path.stat().st_size),
        "sha256": _sha256(path),
    }


def _copy_output(root: Path, source: Path, digest: str) -> str | None:
    """Copy an output into the crate; ``None`` if it is gone or no longer the recorded file."""
    target = root / "outputs" / source.name
    if target.exists():
        target = target.with_name(f"{digest[:8]}-{source.name}")
    target.parent.mkdir(exist_ok=True)
    try:
        shutil.copyfile(source, target)
    except OSError:
        return None
    if _sha256(target) != digest:
        target.unlink()
        return None
    return target.relative_to(root).as_posix()


def _graph(
    root: Path,
    records: list[Record],
    resource: dict[str, Any],
    *,
    license_text: str,
    operator: str | None,
    output_files: dict[str, Path],
    live: bool,
    notes: list[str],
) -> list[dict[str, Any]]:
    run_id = str(records[0].attributes["metron.run.id"])
    app = str(resource.get("service.name", "unknown"))
    action: dict[str, Any] = {
        "@id": f"#run-{run_id}",
        "@type": "CreateAction",
        "name": f"{app} run",
        "instrument": {"@id": "#software"},
        "startTime": _iso(records[0].time_unix_nano),
    }

    entities: list[dict[str, Any]] = []
    parts: list[str] = []
    results: list[dict[str, str]] = []
    objects: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for record in records:
        role = record.attributes.get("metron.file.role")
        if role not in ("input", "output"):
            continue
        name = str(record.attributes["metron.file.name"])
        digest = str(record.attributes["metron.file.sha256"])
        if (role, digest) in seen:
            continue
        seen.add((role, digest))
        relative = None
        if role == "output" and digest in output_files:
            relative = _copy_output(root, output_files[digest], digest)
            if relative is None:
                notes.append(f"output '{name}' changed or disappeared before export")
        if relative is not None:
            entity = _file_entity(root, relative, name, "application/octet-stream")
            parts.append(entity["@id"])
        else:
            entity = {
                "@id": f"#{role}-{len(seen)}",
                "@type": "CreativeWork",
                "name": name,
                "sha256": digest,
            }
        entities.append(entity)
        (objects if role == "input" else results).append({"@id": entity["@id"]})

    console = _file_entity(root, CONSOLE, "Console records", "application/jsonl")
    entities.append(console)
    parts.insert(0, console["@id"])
    results.append({"@id": console["@id"]})

    last = records[-1]
    if last.event_name == RUN_ENDED:
        action["endTime"] = _iso(last.time_unix_nano)
        outcome = str(last.attributes.get("metron.run.outcome", "success"))
        if outcome == "success":
            action["actionStatus"] = {"@id": _STATUS.format("Completed")}
        else:
            action["actionStatus"] = {"@id": _STATUS.format("Failed")}
            action["error"] = str(last.attributes.get("metron.run.error", outcome))
    elif live:
        action["actionStatus"] = {"@id": _STATUS.format("Active")}
        notes.append("snapshot of a run that was still open")
    else:
        action["actionStatus"] = {"@id": _STATUS.format("Failed")}
        action["error"] = "The run was interrupted before it ended."
        notes.append("interrupted run")
    if objects:
        action["object"] = objects
    action["result"] = results

    software: dict[str, Any] = {
        "@id": "#software",
        "@type": "SoftwareApplication",
        "name": app,
        # RO-Crate 1.3 asks for both. The URN identifies the tool; it is not a web address.
        "version": str(resource.get("service.version", "unknown")),
        "url": f"urn:metron:software:{app}",
    }
    if commit := resource.get("metron.build.commit"):
        software["identifier"] = str(commit)
    if operator:
        entities.append({"@id": "#operator", "@type": "Person", "name": operator})
        action["agent"] = {"@id": "#operator"}

    description = "Process evidence: console records, inputs and outputs of one run."
    if any(r.attributes.get("metron.event.legacy") for r in records):
        notes.append("some records are unstructured legacy messages")
    if notes:
        description += " PARTIAL: " + "; ".join(notes) + "."

    return [
        {
            "@id": METADATA,
            "@type": "CreativeWork",
            "conformsTo": {"@id": _CRATE},
            "about": {"@id": "./"},
        },
        {
            "@id": "./",
            "@type": "Dataset",
            "name": f"{app} run {run_id[:8]}",
            "description": description,
            "datePublished": datetime.now(tz=UTC).isoformat(timespec="seconds"),
            "license": license_text,
            "conformsTo": {"@id": _PROFILE},
            "hasPart": [{"@id": part} for part in parts],
            "mentions": {"@id": action["@id"]},
        },
        {
            "@id": _PROFILE,
            "@type": ["CreativeWork", "Profile"],
            "name": "Process Run Crate",
            "version": "0.6",
        },
        software,
        action,
        *entities,
    ]


def write_package(
    console: bytes,
    destination: str | Path,
    *,
    license_text: str = "License not specified.",
    operator: str | None = None,
    output_files: dict[str, Path] | None = None,
    live: bool = False,
    incomplete: bool = False,
    report: Report | None = None,
) -> Path:
    """Package the bytes of a console file under ``destination`` and return the new folder.

    ``output_files`` maps a recorded SHA-256 to the file to copy. With ``live=False`` a file
    without an end record is an interrupted run, which is how a crashed run is recovered.
    """
    records, resource, problems = parse_console(console)
    if not records:
        raise ValueError("The console file holds no readable record.")
    notes: list[str] = []
    if incomplete:
        notes.append("the recorder lost at least one record")
    if problems:
        notes.append(f"{len(problems)} unreadable line(s)")

    parent = Path(destination)
    parent.mkdir(parents=True, exist_ok=True)
    start = datetime.fromtimestamp(records[0].time_unix_nano / 1e9, tz=UTC)
    stem = f"run-{start:%Y%m%dT%H%M%SZ}-{str(records[0].attributes['metron.run.id'])[:8]}"
    # Built aside and renamed at the end, so a failed export leaves no half package.
    with tempfile.TemporaryDirectory(dir=parent, prefix=".evidence-") as staging:
        root = Path(staging) / "crate"
        root.mkdir()
        (root / CONSOLE).write_bytes(console)
        metadata: dict[str, Any] = {
            "@context": [f"{_CRATE}/context", "https://w3id.org/ro/terms/workflow-run/context"],
            "@graph": _graph(
                root,
                records,
                resource,
                license_text=license_text,
                operator=operator,
                output_files=output_files or {},
                live=live,
                notes=notes,
            ),
        }
        add_steps(root, metadata["@graph"], records)
        if report is not None:
            graph = metadata["@graph"]
            dataset = next(entity for entity in graph if entity["@id"] == "./")
            context = ReportContext(
                records,
                resource,
                dataset["description"],
                hashlib.sha256(console).hexdigest(),
            )
            _add_report(root, graph, report, context)
        (root / METADATA).write_bytes(
            json.dumps(metadata, indent=2, ensure_ascii=False).encode("utf-8") + b"\n"
        )
        files = sorted(p for p in root.rglob("*") if p.is_file())
        sums = "".join(f"{_sha256(p)}  {p.relative_to(root).as_posix()}\n" for p in files)
        (root / CHECKSUMS).write_bytes(sums.encode("utf-8"))

        target = parent / stem
        number = 1
        while target.exists():
            number += 1
            target = parent / f"{stem}-{number}"
        root.rename(target)
    return target


def seal(package: str | Path) -> str:
    """SHA-256 of the checksum list: keep it outside the package to prove it was not rewritten."""
    return _sha256(Path(package) / CHECKSUMS)


def verify_package(package: str | Path, *, expected_seal: str | None = None) -> list[str]:
    """Return every problem found; an empty list means the package is consistent."""
    root = Path(package)
    try:
        listed = {}
        for line in (root / CHECKSUMS).read_text(encoding="utf-8").splitlines():
            digest, relative = line.split("  ", 1)
            listed[relative] = digest
        graph = json.loads((root / METADATA).read_text(encoding="utf-8"))["@graph"]
        data = (root / CONSOLE).read_bytes()
    except (OSError, ValueError, KeyError) as exc:
        return [f"the package cannot be read: {type(exc).__name__}: {exc}"]

    problems: list[str] = []
    if expected_seal is not None and seal(root) != expected_seal:
        problems.append("the checksum list does not match the seal kept outside")
    present = {
        p.relative_to(root).as_posix()
        for p in root.rglob("*")
        if p.is_file() and p.name != CHECKSUMS
    }
    problems.extend(f"{name} is missing" for name in sorted(set(listed) - present))
    problems.extend(f"{name} is not in {CHECKSUMS}" for name in sorted(present - set(listed)))
    problems.extend(
        f"{name} was modified"
        for name in sorted(present & set(listed))
        if _sha256(root / name) != listed[name]
    )
    for entity in graph:
        if entity.get("@id") == "./":
            problems.extend(
                f"{part['@id']} is in hasPart but not in the package"
                for part in entity.get("hasPart", [])
                if not (root / unquote(part["@id"])).is_file()
            )
    records, _, unreadable = parse_console(data)
    problems.extend(unreadable)
    problems.extend(check_sequence(records))
    return problems
