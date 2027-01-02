"""raw-machine records its console and tasks with the common Metron names."""

from __future__ import annotations

import ast
from pathlib import Path
from types import SimpleNamespace

from PySide6.QtWidgets import QApplication

from metron_evidence import parse_console
from metron_evidence.catalog import Catalog
from metron_evidence.steps import build_steps, latest_results
from scientific_raw.execution.tasks import TaskCoordinator
from scientific_raw.gui.evidence import OPERATIONS, WorkbenchEvidence
from scientific_raw.gui.state import DevelopParameters
from scientific_raw.i18n import tr_ui

CATALOG = Catalog("raw_machine", Path(__file__).parents[2] / "src/scientific_raw/events.json")


def test_operations_are_declared() -> None:
    assert {op for op in OPERATIONS.values() if op} <= CATALOG.operations


def test_a_recorded_message_keeps_its_key_through_format() -> None:
    text = tr_ui("MainWindow", "log.calibration_summary", "Source={source}").format(source="CAL")
    assert (text, text.ui_id, text.english()) == (
        "Source=CAL",
        "log.calibration_summary",
        "Source=CAL",
    )
    assert type(tr_ui("MainWindow", "menu.file", "File")) is str


def test_console_and_tasks_are_recorded(tmp_path: Path) -> None:
    assert QApplication.instance() or QApplication([])  # the PDF report draws with Qt
    evidence = WorkbenchEvidence(tmp_path / "ev")
    tasks = TaskCoordinator()
    evidence._wrap_tasks(tasks)
    ident = tasks.begin(tr_ui("MainWindow", "input.task_inspecting_raw", "Inspecting RAW"))
    assert ident is not None
    evidence.on_console(tr_ui("MainWindow", "compute.log_cpu", "Compute device: CPU."), False)
    evidence.on_console("free text", True)
    tasks.finish(ident)
    package, _ = evidence.export(tmp_path / "out")
    evidence.close()

    records = parse_console((package / "console.jsonl").read_bytes())[0]
    names = [r.event_name for r in records]
    assert "raw_machine.raw.load.started" in names
    assert "raw_machine.raw.load.finished" in names
    assert "raw_machine.compute.log_cpu" in names
    assert "raw_machine.warnings.warning" in names
    assert CATALOG.undeclared(names) == []


def test_every_console_message_is_in_the_catalogue() -> None:
    """A new message without an entry would be recorded as unstructured text."""
    known = {entry["ui_id"] for entry in CATALOG.events.values() if "ui_id" in entry}
    known |= {"console.warning_prefix", "log.param_changed"}
    sinks = ("._log", "._warning", "tasks.begin", "status_message.emit", "warning_occurred.emit")
    missing = set()
    for path in (Path(__file__).parents[2] / "src/scientific_raw").rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not (isinstance(node, ast.Call) and ast.unparse(node.func).endswith(sinks)):
                continue
            for call in ast.walk(node):
                if isinstance(call, ast.Call) and ast.unparse(call.func) == "tr_ui":
                    key = call.args[1]
                    if isinstance(key, ast.Constant) and key.value not in known:
                        missing.add(key.value)
    assert not missing


def test_results_belong_to_their_operation_and_are_drawn_from_their_sources(tmp_path: Path) -> None:
    assert QApplication.instance() or QApplication([])
    raw, output = tmp_path / "shot.nef", tmp_path / "shot.tif"
    raw.write_bytes(b"raw")
    output.write_bytes(b"tiff")
    evidence = WorkbenchEvidence(tmp_path / "ev")
    step = {"step_id": "demosaic", "operator_id": "r.m", "version": "1", "output_domain": "RGB"}
    evidence._state = SimpleNamespace(
        raw_path=raw,
        params=DevelopParameters(),
        last_export_report={"steps": [{**step, "duration_ms": 1, "resolved_params": {}}]},
        last_export_context={"output_path": str(output)},
    )
    tasks = TaskCoordinator()
    evidence._wrap_tasks(tasks)
    ident = tasks.begin(tr_ui("MainWindow", "export.task_exporting", "Exporting image"))
    assert ident is not None
    tasks.finish(ident)
    package, _ = evidence.export(tmp_path / "out")
    evidence.close()

    records = parse_console((package / "console.jsonl").read_bytes())[0]
    (result,) = latest_results(records)
    assert result["kind"] == "export" and result["sources"][0].startswith("file:")
    owner = next(s for s in build_steps(records) if s.name == "raw_machine.image.export")
    assert [r["kind"] for r in owner.results] == ["export"]
