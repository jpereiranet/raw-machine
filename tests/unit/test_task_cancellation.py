"""Cancel a running task from the waiting dialog or MCP, and force quit a hung one."""

from __future__ import annotations

import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import Qt, QThreadPool
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget

from scientific_raw.core.atomic_io import atomic_write_target
from scientific_raw.core.errors import ScientificRawError
from scientific_raw.execution.cancellation import (
    CancellationToken,
    active_cancellation_token,
    check_cancelled,
)
from scientific_raw.execution.tasks import TaskCoordinator
from scientific_raw.gui.task_dialog import TaskDialog
from scientific_raw.gui.workers import CANCELLED_PREFIX, FunctionWorker


def _app() -> QApplication:
    return QApplication.instance() or QApplication([])


def test_coordinator_cancels_only_the_running_task() -> None:
    tasks = TaskCoordinator()
    assert not tasks.cancel()
    ident = tasks.begin("work")
    token = tasks.token(ident)
    assert not tasks.cancel("other")
    assert tasks.cancel(ident)
    assert token.is_cancelled() and tasks.snapshot()["active"]["cancel_requested"]
    tasks.finish(ident, status="cancelled")
    assert tasks.token(ident) is None and not tasks.cancel()


def test_worker_stops_at_a_checkpoint_and_reports_no_traceback() -> None:
    app = _app()
    started = threading.Event()

    def forever() -> None:
        started.set()
        while True:
            check_cancelled()
            time.sleep(0.005)

    worker = FunctionWorker(forever)
    worker.token = CancellationToken()
    errors: list[str] = []
    worker.signals.error.connect(errors.append)
    QThreadPool.globalInstance().start(worker)
    assert started.wait(5)
    worker.token.cancel()
    assert QThreadPool.globalInstance().waitForDone(5000)
    app.processEvents()
    assert worker.cancelled and errors[0].startswith(CANCELLED_PREFIX)
    assert "Traceback" not in errors[0]


def test_cancelled_output_is_not_published(tmp_path: Path) -> None:
    target = tmp_path / "out.tif"
    token = CancellationToken(commit_on_publish=True)
    with active_cancellation_token(token), pytest.raises(ScientificRawError):
        with atomic_write_target(target) as tmp:
            tmp.write_bytes(b"data")
            token.cancel()
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("commit", [True, False])
def test_cancel_after_publishing(tmp_path: Path, commit: bool) -> None:
    """A tracked export finishes its report; a batch token still stops the next file."""
    token = CancellationToken(commit_on_publish=commit)
    with active_cancellation_token(token):
        with atomic_write_target(tmp_path / "out.tif") as tmp:
            tmp.write_bytes(b"data")
        token.cancel()
        if commit:
            check_cancelled()
        else:
            with pytest.raises(ScientificRawError):
                check_cancelled()


def test_escape_asks_to_cancel_and_keeps_the_dialog() -> None:
    _app()
    parent = QWidget()
    dialog = TaskDialog(parent)
    cancels: list[bool] = []
    quits: list[bool] = []
    dialog.cancel_requested.connect(lambda: cancels.append(True))
    dialog.quit_requested.connect(lambda: quits.append(True))
    dialog.show()
    QTest.keyClick(dialog, Qt.Key.Key_Escape)
    assert cancels == [True] and dialog.isVisible()
    dialog.set_cancelling(True)
    QTest.keyClick(dialog, Qt.Key.Key_Escape)
    assert cancels == [True] and quits == [] and not dialog.cancel_button.isEnabled()
    dialog.hide()


def test_force_quit_ends_the_process_despite_a_hung_worker(tmp_path: Path) -> None:
    script = f"""
import time
from pathlib import Path
from PySide6.QtCore import QRunnable, QThreadPool
from PySide6.QtWidgets import QApplication, QWidget
from scientific_raw.gui import force_quit, window_settings

class Hung(QRunnable):
    def run(self):
        time.sleep(600)

app = QApplication([])
force_quit.dump_directory = lambda: Path({str(tmp_path)!r})
window_settings.save = lambda *args: None
QThreadPool.globalInstance().start(Hung())
time.sleep(0.2)
force_quit.force_quit(QWidget())
"""
    result = subprocess.run([sys.executable, "-c", script], timeout=60, capture_output=True)
    assert result.returncode == 1, result.stderr
    dump = next(tmp_path.glob("force-quit-*.txt")).read_text(encoding="utf-8")
    assert "in run" in dump


def test_cancel_button_ends_a_window_task_without_an_error_dialog(monkeypatch) -> None:
    from PySide6.QtWidgets import QMessageBox

    from scientific_raw.gui.main_window import ScientificRawMainWindow

    app = _app()
    errors: list[str] = []
    monkeypatch.setattr(QMessageBox, "critical", lambda _parent, _title, text: errors.append(text))

    def forever() -> None:
        while True:
            check_cancelled()
            time.sleep(0.005)

    window = ScientificRawMainWindow()
    try:
        task_id = window._start_mcp_read_task("inspect_raw", forever)
        window._task_dialog.show()
        window._task_dialog.cancel_button.click()
        deadline = time.monotonic() + 5
        while window.state.tasks.snapshot()["active"] is not None:
            assert time.monotonic() < deadline
            app.processEvents()
        assert window.state.tasks.snapshot(task_id)["requested"]["status"] == "cancelled"
        assert not window._task_dialog.isVisible() and errors == []
    finally:
        window.close()
