"""Global capture of uncaught exceptions, logging and run boundaries."""

from __future__ import annotations

import logging
import sys
import threading
from collections.abc import Iterator
from pathlib import Path

import pytest

from metron_evidence import (
    EvidenceRecorder,
    GlobalCapture,
    Record,
    RunSession,
    Severity,
    check_sequence,
    parse_console,
)


@pytest.fixture
def recorder(tmp_path: Path) -> EvidenceRecorder:
    return EvidenceRecorder(tmp_path, app="demo", app_version="1.0")


@pytest.fixture
def capture(recorder: EvidenceRecorder, monkeypatch: pytest.MonkeyPatch) -> Iterator[GlobalCapture]:
    # Stand-ins for the previous hooks, so the deliberate errors are not printed or collected.
    monkeypatch.setattr(sys, "excepthook", lambda *args: None)
    monkeypatch.setattr(threading, "excepthook", lambda args: None)
    installed = GlobalCapture(lambda: recorder)
    installed.install()
    yield installed
    installed.uninstall()


def _records(recorder: EvidenceRecorder) -> list[Record]:
    return parse_console(recorder.path.read_bytes())[0]


def _raise() -> None:
    raise ValueError("boom")


def test_uncaught_exceptions_of_main_and_background_threads(
    recorder: EvidenceRecorder, capture: GlobalCapture
) -> None:
    try:
        _raise()
    except ValueError:
        sys.excepthook(*sys.exc_info())  # type: ignore[arg-type]
    thread = threading.Thread(target=_raise, name="fit")
    thread.start()
    thread.join()

    main, background = _records(recorder)[1:]
    assert main.event_name == "demo.system.uncaught.exception"
    assert background.event_name == "demo.system.thread.exception"
    assert background.attributes["metron.param.thread"] == "fit"
    for record in (main, background):
        assert record.severity_number == Severity.ERROR
        assert "_raise" in record.attributes["exception.stacktrace"]


def test_logging_from_warning_upwards(
    recorder: EvidenceRecorder, capture: GlobalCapture, capsys: pytest.CaptureFixture[str]
) -> None:
    log = logging.getLogger("demo.module")
    log.info("ignored")
    log.warning("low %s", "coverage")
    try:
        _raise()
    except ValueError:
        log.exception("fit failed")

    warned, failed = _records(recorder)[1:]
    assert (warned.severity_text, warned.body) == ("WARN", "low coverage")
    assert warned.attributes["metron.param.logger"] == "demo.module"
    assert failed.severity_text == "ERROR"
    assert failed.body == "fit failed"
    assert failed.attributes["exception.type"] == "ValueError"


def test_uninstall_restores_the_previous_hooks(recorder: EvidenceRecorder) -> None:
    before = (sys.excepthook, threading.excepthook, sys.unraisablehook)
    handlers = list(logging.getLogger().handlers)
    installed = GlobalCapture(lambda: recorder)
    installed.install()
    installed.install()
    installed.uninstall()

    assert (sys.excepthook, threading.excepthook, sys.unraisablehook) == before
    assert logging.getLogger().handlers == handlers


def test_runs_rotate_only_when_they_hold_something(tmp_path: Path) -> None:
    session = RunSession(lambda: EvidenceRecorder(tmp_path, app="demo", app_version="1.0"))
    first = session.current()
    assert first is not None
    session.new_run()
    assert session.current() is first

    first.log("stage.loaded", Severity.INFO, "Loaded.")
    session.new_run()
    second = session.current()
    assert second is not None and second is not first
    session.end()

    assert session.current() is None
    for run in (first, second):
        assert check_sequence(_records(run)) == []
