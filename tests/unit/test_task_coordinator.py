"""Task ownership and MCP observability."""

from threading import Event, Thread

import pytest

from scientific_raw.execution.tasks import TaskCoordinator
from scientific_raw.mcp.controller import ScientificRawAgentController
from scientific_raw.mcp.exceptions import ScientificRawMcpError
from scientific_raw.mcp.server import build_default_registry


def test_task_exclusion_and_finish_are_owned():
    tasks = TaskCoordinator()
    first = tasks.begin("Detectando carta")
    assert first and tasks.begin("Exportando") is None
    assert tasks.update(first, phase="Procesando", completed=2, total=5, unit="imágenes")
    assert tasks.snapshot()["active"]["progress"] == {
        "completed": 2,
        "total": 5,
        "unit": "imágenes",
    }
    with pytest.raises(ValueError):
        tasks.update(first, completed=6, total=5)
    assert not tasks.finish("unknown")
    assert tasks.snapshot()["active"]["id"] == first
    assert tasks.finish(first, error="falló")
    assert tasks.snapshot()["last"]["status"] == "failed"
    second = tasks.begin("Exportando")
    assert second
    assert tasks.finish(second)
    assert tasks.snapshot(first)["requested"]["status"] == "failed"


def test_mcp_busy_allows_read_only_calls():
    controller = ScientificRawAgentController()
    registry = build_default_registry(controller)
    task = controller.session.tasks.begin("Generando vista previa")
    assert registry.call_tool("get_task_status", {})["data"]["active"]["id"] == task
    with pytest.raises(ScientificRawMcpError) as exc:
        registry.call_tool("update_parameters", {"mode": "standard"})
    assert exc.value.mcp_code == "TASK_BUSY"
    assert controller.session.tasks.finish(task)
    assert registry.call_tool("get_task_status", {})["data"]["active"] is None


def test_headless_mcp_serializes_concurrent_writes():
    controller = ScientificRawAgentController()
    registry = build_default_registry(controller)
    started, release = Event(), Event()

    def work(_args):
        started.set()
        assert release.wait(5)
        return {"ok": True}

    registry.register_tool(name="test_long_write", description="test", handler=work)
    thread = Thread(target=lambda: registry.call_tool("test_long_write", {}))
    thread.start()
    try:
        assert started.wait(5)
        active = registry.call_tool("get_task_status", {})["data"]["active"]
        assert active["name"] == "test_long_write" and active["origin"] == "mcp"
        with pytest.raises(ScientificRawMcpError) as exc:
            registry.call_tool("update_parameters", {"mode": "standard"})
        assert exc.value.mcp_code == "TASK_BUSY"
    finally:
        release.set()
        thread.join(5)
    assert not thread.is_alive()
    assert controller.session.tasks.snapshot()["last"]["status"] == "completed"
    finished_id = controller.session.tasks.snapshot()["last"]["id"]
    assert (
        registry.call_tool("get_task_status", {"task_id": finished_id})["data"]["requested"][
            "status"
        ]
        == "completed"
    )


def test_gui_retries_preview_without_ambiguous_baseline(monkeypatch, tmp_path):
    import time

    from PySide6.QtWidgets import QApplication

    from scientific_raw import scratch
    from scientific_raw.core.errors import ErrorCode, ScientificRawError
    from scientific_raw.gui.main_window import ScientificRawMainWindow

    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(scratch, "configured_directory", lambda: tmp_path)
    calls = []

    def render(*args, **kwargs):
        calls.append(kwargs["apply_baseline_exposure"])
        if calls[-1]:
            raise ScientificRawError(
                ErrorCode.MISSING_CALIBRATION_CONTEXT,
                "CATALOG_BASELINE_EXPOSURE_UNAVAILABLE: no unique value",
            )
        raise ValueError("synthetic preview stopped")

    monkeypatch.setattr("scientific_raw.gui.window_parts.preview.render_stored_preview", render)
    window = ScientificRawMainWindow(start_mcp=False)
    try:
        window.color_section.baseline_check.setChecked(True)
        window.state.raw_path = tmp_path / "sample.cr2"
        window._run_fast_preview()
        deadline = time.monotonic() + 10
        while len(calls) < 2 and time.monotonic() < deadline:
            app.processEvents()
            time.sleep(0.01)
        assert calls == [True, False]
        assert not window.state.params.apply_baseline_exposure
        assert not window.color_section.baseline_check.isChecked()
        assert "BaselineExposure" in window.warnings_view.toPlainText()
        assert (
            window.mcp_bridge.controller.get_parameters()["data"]["parameters"][
                "apply_baseline_exposure"
            ]
            is False
        )
    finally:
        window.pool.waitForDone(5000)
        app.processEvents()
        window.close()


def test_gui_chart_measurement_runs_off_thread_and_updates_on_completion(monkeypatch, tmp_path):
    from types import SimpleNamespace

    from PySide6.QtWidgets import QApplication

    from scientific_raw import scratch
    from scientific_raw.gui.main_window import ScientificRawMainWindow

    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(scratch, "configured_directory", lambda: tmp_path)
    window = ScientificRawMainWindow(start_mcp=False)
    started, release = Event(), Event()
    raw = tmp_path / "sample.raw"
    patch = SimpleNamespace(patch_id="A1", raw=None, raw_selection=None)
    frame = SimpleNamespace(buffer=SimpleNamespace(data=None, masks=None))
    preview = SimpleNamespace(linear_rgb=None, calibrated_rgb=False)
    window.state.raw_path = raw
    window.preview_service._cached_path = raw
    window.preview_service._cached_frame = frame
    window.preview_service._cached_pattern = (("R", "G1"), ("G2", "B"))
    window._latest_preview = preview
    window._chart_patches = (patch,)
    applied = []

    def measure(*args):
        started.set()
        assert release.wait(5)
        return {"result": 1}

    monkeypatch.setattr("scientific_raw.gui.window_parts.chart.measure_cfa", measure)
    monkeypatch.setattr(
        "scientific_raw.gui.window_parts.chart.preview_patch_color", lambda *a, **k: {}
    )
    monkeypatch.setattr(window, "_measure_chart_cfa", lambda **kwargs: applied.append(kwargs))
    try:
        window._start_chart_measurement()
        assert started.wait(5)
        assert window.state.tasks.snapshot()["active"]["name"] == "Measuring chart"
        assert window.state.tasks.snapshot()["active"]["kind"] == "chart_measure"
        assert not window._task_dialog.isVisible()  # opens only if the task lasts
        window._task_dialog_delay.timeout.emit()
        assert window._task_dialog.isVisible()
        active_id = window.state.tasks.snapshot()["active"]["id"]
        window.state.tasks.update(
            active_id, phase="Midiendo parches", completed=1, total=2, unit="parches"
        )
        window._refresh_task_progress()
        assert window._task_dialog.label.text() == "Midiendo parches"
        assert window._task_dialog.progress.maximum() == 2
        assert window._task_dialog.progress.value() == 1
        release.set()
        assert window.pool.waitForDone(5000)
        app.processEvents()
        assert applied[0]["_precomputed"][0][0] == "A1"
        assert window.state.tasks.snapshot()["active"] is None
        assert not window._task_dialog.isVisible()
    finally:
        release.set()
        window.close()


def test_worker_start_failure_releases_modal(monkeypatch, tmp_path):
    from types import SimpleNamespace

    from PySide6.QtWidgets import QApplication

    from scientific_raw import scratch
    from scientific_raw.gui.main_window import ScientificRawMainWindow

    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(scratch, "configured_directory", lambda: tmp_path)
    window = ScientificRawMainWindow(start_mcp=False)
    raw = tmp_path / "sample.raw"
    window.state.raw_path = raw
    window.preview_service._cached_path = raw
    window.preview_service._cached_frame = SimpleNamespace(
        buffer=SimpleNamespace(data=None, masks=None)
    )
    window.preview_service._cached_pattern = (("R", "G1"), ("G2", "B"))
    window._latest_preview = SimpleNamespace(linear_rgb=None, calibrated_rgb=False)
    window._chart_patches = (SimpleNamespace(patch_id="A1", raw=None, raw_selection=None),)

    def fail(_worker):
        raise RuntimeError("no se pudo iniciar")

    original_pool = window.pool
    window.pool = SimpleNamespace(start=fail)
    try:
        window._start_chart_measurement()
        app.processEvents()
        assert window.state.tasks.snapshot()["active"] is None
        assert window.state.tasks.snapshot()["last"]["status"] == "failed"
        assert not window._task_dialog.isVisible()
    finally:
        window.pool = original_pool
        window.close()


@pytest.mark.parametrize("kind", ["wb", "tone"])
def test_gui_chart_diagnostic_runs_on_worker(monkeypatch, tmp_path, kind):
    from types import SimpleNamespace

    from PySide6.QtWidgets import QApplication

    from scientific_raw import scratch
    from scientific_raw.gui.main_window import ScientificRawMainWindow

    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(scratch, "configured_directory", lambda: tmp_path)
    window = ScientificRawMainWindow(start_mcp=False)
    started, release = Event(), Event()
    frame = SimpleNamespace(
        sensor=SimpleNamespace(black_level_per_plane={}, white_level_per_plane={}),
        buffer=SimpleNamespace(data=None, masks=None),
    )
    window.preview_service._cached_frame = frame
    window.preview_service._cached_insp = SimpleNamespace(camera_whitebalance=None)
    window.preview_service._cached_pattern = (("R", "G1"), ("G2", "B"))
    window._calibration_inputs = ([], object(), ("A", "B"))
    window._chart_patches = ()
    profile = SimpleNamespace(profile_sha256="profile", effective_camera_neutral=(1.0, 1.0, 1.0))
    monkeypatch.setattr(
        "scientific_raw.gui.window_parts.chart_tuning._resolve_profile_inputs",
        lambda *a, **k: (None, "manifest", profile, None),
    )
    monkeypatch.setattr(
        "scientific_raw.gui.window_parts.chart_tuning._resolve_wb_neutral",
        lambda *a, **k: (1.0, 1.0, 1.0),
    )

    def tone(*args, **kwargs):
        started.set()
        assert release.wait(5)
        return (None, None, [], [], [], None)

    def wb(*args, **kwargs):
        started.set()
        assert release.wait(5)
        return SimpleNamespace(neutral=(1, 1, 1)), [], []

    monkeypatch.setattr("scientific_raw.gui.window_parts.chart_tuning.estimate_chart_tone", tone)
    monkeypatch.setattr("scientific_raw.gui.window_parts.chart_tuning.estimate_chart_wb", wb)
    monkeypatch.setattr(
        "scientific_raw.gui.window_parts.chart_tuning.predict_wb_delta_e_impact", lambda *a, **k: {}
    )
    applied = []
    monkeypatch.setattr(
        window,
        "_diagnose_wb" if kind == "wb" else "_diagnose_tonal",
        lambda **kw: applied.append(kw["_computed"]),
    )
    try:
        window._start_chart_diagnostic(kind)
        assert started.wait(5)
        assert window.state.tasks.snapshot()["active"] is not None
        release.set()
        assert window.pool.waitForDone(5000)
        app.processEvents()
        assert applied and applied[0][0:2] == ("manifest", "profile")
        assert window.state.tasks.snapshot()["active"] is None
    finally:
        release.set()
        window.close()


def test_task_coordinator_finish_requires_explicit_cancelled_status():
    tasks = TaskCoordinator()

    # An ordinary error containing "[CANCELLED]" or "Cancelada" must NOT flip status to cancelled.
    t1 = tasks.begin("Job 1")
    assert t1 is not None
    assert tasks.finish(t1, error="Upstream reported [CANCELLED] token")
    assert tasks.snapshot(t1)["requested"]["status"] == "failed"

    t2 = tasks.begin("Job 2")
    assert t2 is not None
    assert tasks.finish(t2, error="Cancelada")
    assert tasks.snapshot(t2)["requested"]["status"] == "failed"

    # Passing status="cancelled" marks the task cancelled even with custom or None error text.
    t3 = tasks.begin("Job 3")
    assert t3 is not None
    assert tasks.finish(t3, status="cancelled", error="Stopped by user")
    snap3 = tasks.snapshot(t3)["requested"]
    assert snap3["status"] == "cancelled"
    assert snap3["error"] == "Stopped by user"

    t4 = tasks.begin("Job 4")
    assert t4 is not None
    with pytest.raises(ValueError, match="Unsupported task status"):
        tasks.finish(t4, status="invalid")  # type: ignore[arg-type]
    assert tasks.snapshot()["active"]["id"] == t4
    assert tasks.finish(t4, status="cancelled")
    assert tasks.snapshot(t4)["requested"]["status"] == "cancelled"


def test_function_worker_marks_cancelled_on_cancelled_error():
    from PySide6.QtCore import QCoreApplication

    from scientific_raw.core.errors import ErrorCode, ScientificRawError
    from scientific_raw.gui.workers import FunctionWorker

    _ = QCoreApplication.instance() or QCoreApplication([])

    def _raise_cancel():
        raise ScientificRawError(ErrorCode.CANCELLED, "aborted")

    worker = FunctionWorker(_raise_cancel)
    seen_errors: list[str] = []
    worker.signals.error.connect(seen_errors.append)
    worker.run()
    assert worker.cancelled is True
    assert len(seen_errors) == 1

    def _raise_fail():
        raise RuntimeError("boom")

    worker2 = FunctionWorker(_raise_fail)
    worker2.run()
    assert worker2.cancelled is False


def test_function_worker_reports_disk_full_without_traceback():
    import errno

    from PySide6.QtCore import QCoreApplication

    from scientific_raw.gui.workers import FunctionWorker

    _ = QCoreApplication.instance() or QCoreApplication([])

    def _raise_full():
        try:
            raise OSError(errno.ENOSPC, "No space left on device")
        except OSError:
            # numpy.memmap raises a second ENOSPC while handling the first one.
            raise OSError(errno.ENOSPC, "No space left on device") from None

    worker = FunctionWorker(_raise_full)
    seen_errors: list[str] = []
    worker.signals.error.connect(seen_errors.append)
    worker.run()
    assert len(seen_errors) == 1
    assert "disk space" in seen_errors[0]
    assert "Traceback" not in seen_errors[0]
    assert len(seen_errors[0].splitlines()) == 1
