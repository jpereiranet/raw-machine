"""Recorder, line format and privacy rules of the process evidence package."""

from __future__ import annotations

import json
import re
import subprocess
import sys
import threading
from pathlib import Path

import pytest

from metron_evidence import EvidenceRecorder, Redactor, Severity, check_sequence, parse_console

SPEC = Path(__file__).parents[3] / "docs/specifications/ESPEC_EVIDENCIA_DE_PROCESO_OTEL_ROCRATE.md"


def _recorder(tmp_path: Path, **kwargs: object) -> EvidenceRecorder:
    return EvidenceRecorder(tmp_path, app="demo", app_version="1.0", **kwargs)  # type: ignore[arg-type]


def _records(recorder: EvidenceRecorder) -> list:
    records, _, problems = parse_console(recorder.path.read_bytes())
    assert problems == []
    return records


def _lines(recorder: EvidenceRecorder) -> list[dict]:
    return [json.loads(line) for line in recorder.path.read_bytes().split(b"\n") if line]


def test_every_line_validates_against_the_schema_of_the_specification(tmp_path: Path) -> None:
    jsonschema = pytest.importorskip("jsonschema")
    blocks = re.findall(r"```json\n(.*?)```", SPEC.read_text(encoding="utf-8"), re.S)
    schema = next(b for b in map(json.loads, blocks) if "$defs" in b)
    recorder = _recorder(tmp_path)
    recorder.log("stage.loaded", Severity.INFO, "Loaded.", params={"n": 3, "x": float("nan")})
    with recorder.operation("stage.fit", block="5.1"):
        recorder.warning("stage.warning", "Low coverage.")
    recorder.end()

    validator = jsonschema.Draft202012Validator(schema)
    for line in _lines(recorder):
        assert list(validator.iter_errors(line)) == []
    assert check_sequence(_records(recorder)) == []


def test_operation_records_outcome_duration_and_shared_trace(tmp_path: Path) -> None:
    recorder = _recorder(tmp_path)
    with pytest.raises(ValueError), recorder.operation("profiles.export", params={"size": 33}):
        recorder.log("profiles.detail", Severity.INFO, "Inside.")
        raise ValueError("Matrix is singular.")

    started, inside, failed, finished = _records(recorder)[1:]
    assert started.event_name == "demo.profiles.export.started"
    assert started.attributes["metron.param.size"] == 33
    assert failed.event_name == "demo.profiles.export.exception"
    assert failed.severity_number == Severity.ERROR
    assert failed.attributes["exception.type"] == "ValueError"
    assert "Traceback" in failed.attributes["exception.stacktrace"]
    assert finished.attributes["metron.operation.outcome"] == "failure"
    assert finished.attributes["metron.operation.duration_ms"] >= 0
    assert len({r.trace_id for r in (started, inside, failed, finished)}) == 1


def test_operation_can_finish_from_another_thread_only_once(tmp_path: Path) -> None:
    recorder = _recorder(tmp_path)
    operation = recorder.start_operation("models.fit")
    thread = threading.Thread(target=operation.succeed)
    thread.start()
    thread.join()
    operation.fail("late")
    recorder.end()

    events = [r.event_name for r in _records(recorder)]
    assert events.count("demo.models.fit.finished") == 1
    assert "demo.models.fit.exception" not in events


def test_unfinished_operation_and_missing_end_are_reported(tmp_path: Path) -> None:
    recorder = _recorder(tmp_path)
    recorder.start_operation("models.fit")

    problems = check_sequence(_records(recorder))
    assert any("never finished" in p for p in problems)
    assert any("metron.run.ended" in p for p in problems)


def test_concurrent_records_stay_contiguous(tmp_path: Path) -> None:
    recorder = _recorder(tmp_path)

    def emit() -> None:
        for _ in range(100):
            recorder.log("stage.tick", Severity.INFO, "Tick.")

    threads = [threading.Thread(target=emit) for _ in range(6)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    recorder.end()

    records = _records(recorder)
    assert len(records) == 602
    assert check_sequence(records) == []


def test_recording_never_raises_and_marks_the_run_incomplete(tmp_path: Path) -> None:
    failures: list[str] = []
    recorder = _recorder(tmp_path, on_failure=failures.append)
    recorder.log("stage.bad", Severity.INFO, "x", origin="nowhere")
    recorder.end()
    recorder.log("stage.late", Severity.INFO, "x")

    assert recorder.incomplete
    assert len(failures) == 2
    assert [r.event_name for r in _records(recorder)] == ["metron.run.started", "metron.run.ended"]


def test_broken_listener_loses_no_record(tmp_path: Path) -> None:
    failures: list[str] = []
    recorder = _recorder(tmp_path, on_failure=failures.append)
    seen: list[str] = []
    recorder.subscribe(lambda record: seen.append(record.body))
    recorder.subscribe(lambda record: 1 / 0)  # type: ignore[arg-type,return-value]
    recorder.log("stage.loaded", Severity.INFO, "Loaded.")

    assert seen == ["Loaded."]
    assert len(_records(recorder)) == 2
    assert not recorder.incomplete
    assert "ZeroDivisionError" in failures[0]


def test_records_survive_a_killed_process(tmp_path: Path) -> None:
    script = (
        "import os, sys\n"
        "from metron_evidence import EvidenceRecorder, Severity\n"
        "r = EvidenceRecorder(sys.argv[1], app='demo', app_version='1')\n"
        "r.log('stage.loaded', Severity.INFO, 'Loaded.')\n"
        "os._exit(3)\n"
    )
    done = subprocess.run([sys.executable, "-c", script, str(tmp_path)], check=False)
    assert done.returncode == 3

    console = next(tmp_path.glob("*/console.jsonl"))
    records, _, problems = parse_console(console.read_bytes())
    assert [r.body for r in records] == ["Run started.", "Loaded."]
    assert problems == []


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (r"Saved C:\Users\Ana Ruiz\shots\chart.dng now", "Saved chart.dng now"),
        (r'File "D:\lab\code\x.py", line 3', 'File "x.py", line 3'),
        (r"\\server\share\dir\chart.dng", "chart.dng"),
        ("read /home/ana/shots/chart.dng failed", "read chart.dng failed"),
        ("see https://example.org/a/b and a / b / c", "see https://example.org/a/b and a / b / c"),
        ("relative out/profile.dcp stays", "relative out/profile.dcp stays"),
        ("Authorization: Bearer abcdefgh12345678", "Authorization: Bearer [redacted]"),
        ("token=abc123&x=1", "token=[redacted]&x=1"),
    ],
)
def test_redaction(text: str, expected: str) -> None:
    assert Redactor(home=Path("/nonexistent/home")).text(text) == expected


def test_project_root_becomes_relative(tmp_path: Path) -> None:
    redactor = Redactor([tmp_path])
    assert redactor.text(f"{tmp_path / 'out' / 'a.dcp'}") in ("out\\a.dcp", "out/a.dcp")


def test_home_directory_never_names_the_user() -> None:
    home = Path.home()
    redactor = Redactor()
    assert redactor.text(f"home is {home}") == "home is ~"
    assert redactor.text(str(home / "Fotos de Ana" / "chart.dng")) == "chart.dng"


def test_no_absolute_path_or_secret_reaches_the_file(tmp_path: Path) -> None:
    recorder = _recorder(tmp_path)
    recorder.log(
        "stage.loaded",
        Severity.INFO,
        f"Loaded {tmp_path / 'chart.dng'}",
        params={"path": tmp_path / "chart.dng", "api_key": "sk-123", "nested": {"token": "t0"}},
        ui_message=f"Cargado {tmp_path / 'chart.dng'}",
    )
    try:
        (tmp_path / "missing" / "file.dng").read_bytes()
    except OSError as exc:
        recorder.exception("stage.read", exc)

    text = recorder.path.read_text(encoding="utf-8")
    assert "sk-123" not in text
    assert '"t0"' not in text
    for private in (str(tmp_path), str(Path.home())):
        assert private not in text and private.replace("\\", "/") not in text
        assert private.replace("\\", "\\\\") not in text


@pytest.mark.parametrize(
    "path",
    [
        r"C:\\Users\\Ana\\datasets\\chart.tif",  # as it appears inside a repr() or a JSON text
        r"\\\\server\\share\\Ana\\chart.tif",
    ],
)
def test_a_path_with_doubled_separators_keeps_only_its_name(path: str) -> None:
    text = Redactor().text(f"params={{'output_path': '{path}'}}")
    assert text == "params={'output_path': 'chart.tif'}"
