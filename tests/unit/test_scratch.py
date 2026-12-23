"""Scratch lifecycle must never remove unrelated files or active work."""

import subprocess
import sys
from pathlib import Path

import pytest

from scientific_raw import scratch


def test_persistent_setting_and_isolated_leases(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = tmp_path / "config" / "settings.json"
    base = tmp_path / "scratch"
    base.mkdir()
    other = base / "unrelated.txt"
    other.write_text("keep", encoding="utf-8")
    monkeypatch.setattr(scratch, "settings_path", lambda: settings)
    scratch.save_directory(base)
    assert scratch.configured_directory() == base.resolve()
    session = scratch.ScratchSession()
    with session.lease() as work:
        (work / "data").write_text("active", encoding="utf-8")
        capture = work.parent
        session.rotate()
        assert (work / "data").exists()
        with pytest.raises(ValueError):
            session.reset()
    assert not capture.exists()
    session.close()
    assert other.read_text(encoding="utf-8") == "keep"


def test_close_defers_cleanup_until_worker_finishes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(scratch, "configured_directory", lambda: tmp_path)
    session = scratch.ScratchSession()
    with session.lease() as work:
        root = work.parent.parent
        session.close()
        assert work.exists()
    assert not root.exists()


def test_reject_non_directory(tmp_path: Path) -> None:
    file = tmp_path / "file"
    file.write_text("x", encoding="utf-8")
    with pytest.raises((ValueError, OSError)):
        scratch.validate_directory(file)


def test_recovery_keeps_live_and_unmarked_directories(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(scratch, "configured_directory", lambda: tmp_path)
    session = scratch.ScratchSession()
    with session.lease() as work:
        live = work.parent.parent
        namespace = live.parent
        abandoned = namespace / "session-abandoned"
        abandoned.mkdir()
        (abandoned / scratch._OWNER_FILE).write_bytes(b"1")
        (abandoned / "data").write_bytes(b"x")
        unmarked = namespace / "session-unmarked"
        unmarked.mkdir()
        assert scratch.recover_abandoned_sessions() == []
        assert live.exists()
        assert not abandoned.exists()
        assert unmarked.exists()
    session.close()


def test_recovery_after_process_termination(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(scratch, "configured_directory", lambda: tmp_path)
    script = """
import sys, time
from pathlib import Path
from scientific_raw import scratch
scratch.configured_directory = lambda: Path(sys.argv[1])
s = scratch.ScratchSession()
with s.lease() as work:
    print(work.parent.parent, flush=True)
    time.sleep(60)
"""
    child = subprocess.Popen(
        [sys.executable, "-c", script, str(tmp_path)],
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        assert child.stdout is not None
        root = Path(child.stdout.readline().strip())
        assert root.is_dir()
        assert scratch.recover_abandoned_sessions() == []
        assert root.is_dir()
    finally:
        child.terminate()
        child.wait(timeout=10)
        if child.stdout is not None:
            child.stdout.close()
    assert scratch.recover_abandoned_sessions() == []
    assert not root.exists()


def test_mcp_settings_reject_changes_during_active_work(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from scientific_raw.mcp.controller import ScientificRawAgentController
    from scientific_raw.mcp.exceptions import McpParameterError
    from scientific_raw.mcp.server import build_default_registry

    monkeypatch.setattr(scratch, "settings_path", lambda: tmp_path / "settings.json")
    first = tmp_path / "first"
    second = tmp_path / "second"
    first.mkdir()
    second.mkdir()
    controller = ScientificRawAgentController()
    registry = build_default_registry(controller)
    registry.call_tool("set_scratch_directory", {"directory": str(first)})
    assert registry.call_tool("get_scratch_settings", {})["data"]["directory"] == str(
        first.resolve()
    )
    with controller.session.scratch.lease():
        with pytest.raises(McpParameterError):
            registry.call_tool("set_scratch_directory", {"directory": str(second)})
        assert scratch.configured_directory() == first.resolve()
    registry.call_tool("set_scratch_directory", {"directory": str(second)})
    assert scratch.configured_directory() == second.resolve()
    controller.session.scratch.close()


def test_gui_preferences_save_directory(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication, QDialog, QLineEdit

    from scientific_raw.gui.main_window import ScientificRawMainWindow

    monkeypatch.setattr(scratch, "settings_path", lambda: tmp_path / "settings.json")
    scratch.save_directory(tmp_path)
    chosen = tmp_path / "chosen"
    chosen.mkdir()
    app = QApplication.instance() or QApplication([])
    window = ScientificRawMainWindow()
    try:
        assert "Options" in [action.text() for action in window.menuBar().actions()]

        def accept_preferences() -> None:
            dialog = app.activeModalWidget()
            assert isinstance(dialog, QDialog)
            edit = dialog.findChild(QLineEdit)
            assert edit is not None
            edit.setText(str(chosen))
            dialog.accept()

        QTimer.singleShot(0, accept_preferences)
        window._scratch_preferences()
        assert scratch.configured_directory() == chosen.resolve()
    finally:
        window.close()


def test_preview_mapping_lives_until_last_consumer_releases_view(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import gc

    import numpy as np

    from scientific_raw.gui.preview_service import PreviewResult, store_preview_on_disk

    monkeypatch.setattr(scratch, "configured_directory", lambda: tmp_path)
    session = scratch.ScratchSession()
    pixels = np.arange(48, dtype=np.float32).reshape(4, 4, 3) / 48
    preview = PreviewResult(
        (pixels * 255).astype(np.uint8),
        pixels.copy(),
        0.0,
        0.0,
        True,
        xyz_d50=pixels.copy(),
    )
    preview = store_preview_on_disk(preview, session)
    assert preview.storage == "scratch_memmap"
    assert session.status()["active_previews"] == 1
    assert session.status()["active_jobs"] == 0
    assert isinstance(preview.linear_rgb, np.memmap)
    np.testing.assert_array_equal(preview.linear_rgb, pixels)
    np.testing.assert_array_equal(preview.xyz_d50, pixels)
    np.testing.assert_array_equal(preview.display_rgb_u8, (pixels * 255).astype(np.uint8))
    consumer_view = np.asarray(preview.linear_rgb)[1:3, 1:3]
    capture = Path(str(session.status()["capture_directory"]))
    session.rotate()
    del preview
    gc.collect()
    np.testing.assert_array_equal(consumer_view, pixels[1:3, 1:3])
    assert capture.exists()
    del consumer_view
    gc.collect()
    assert not capture.exists()
    session.close()


def test_preview_can_outlive_directory_change(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import gc

    import numpy as np

    from scientific_raw.gui.preview_service import PreviewResult, store_preview_on_disk

    first = tmp_path / "first"
    second = tmp_path / "second"
    first.mkdir()
    second.mkdir()
    monkeypatch.setattr(scratch, "settings_path", lambda: tmp_path / "settings.json")
    scratch.save_directory(first)
    session = scratch.ScratchSession()
    preview = store_preview_on_disk(
        PreviewResult(np.zeros((2, 2, 3), np.uint8), np.ones((2, 2, 3), np.float32), 0, 0, False),
        session,
    )
    old_root = Path(str(session.status()["session_directory"]))
    session.retire_for_reconfiguration()
    scratch.save_directory(second)
    assert old_root.exists()
    np.testing.assert_array_equal(preview.linear_rgb, 1)
    del preview
    gc.collect()
    assert not old_root.exists()


def test_gui_close_releases_display_and_histogram_mappings(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import gc

    import numpy as np
    from PySide6.QtWidgets import QApplication

    from scientific_raw.gui.main_window import ScientificRawMainWindow
    from scientific_raw.gui.preview_service import PreviewResult, store_preview_on_disk

    monkeypatch.setattr(scratch, "settings_path", lambda: tmp_path / "settings.json")
    scratch.save_directory(tmp_path)
    app = QApplication.instance() or QApplication([])
    window = ScientificRawMainWindow()
    preview = store_preview_on_disk(
        PreviewResult(np.zeros((8, 8, 3), np.uint8), np.ones((8, 8, 3), np.float32), 0, 0, False),
        window.state.scratch,
    )
    root = Path(str(window.state.scratch.status()["session_directory"]))
    window._on_preview_ready(window._preview_generation, preview)
    del preview
    window.close()
    app.processEvents()
    gc.collect()
    assert not root.exists()


def test_preview_storage_failure_releases_lease(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import numpy as np

    from scientific_raw.gui.preview_service import PreviewResult, store_preview_on_disk

    monkeypatch.setattr(scratch, "configured_directory", lambda: tmp_path)
    session = scratch.ScratchSession()
    preview = PreviewResult(
        np.zeros((2, 2, 3), np.uint8), np.ones((2, 2, 3), np.float32), 0, 0, False
    )

    def fail_save(*args: object, **kwargs: object) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(np, "save", fail_save)
    with pytest.raises(OSError, match="disk full"):
        store_preview_on_disk(preview, session)
    assert session.status()["active_previews"] == 0
    session.close()


def test_headless_mcp_preview_reports_disk_storage(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import gc

    import numpy as np

    from scientific_raw.gui.preview_service import PreviewResult
    from scientific_raw.mcp.controller import ScientificRawAgentController

    monkeypatch.setattr(scratch, "configured_directory", lambda: tmp_path)
    controller = ScientificRawAgentController()
    controller.session.raw_path = tmp_path / "synthetic.raw"
    preview = PreviewResult(
        np.zeros((2, 2, 3), np.uint8), np.ones((2, 2, 3), np.float32), 0, 0, False
    )
    monkeypatch.setattr(
        controller.preview_service, "render_fast_preview", lambda *a, item=preview, **k: item
    )
    assert controller.render_preview()["data"]["storage"] == "scratch_memmap"
    assert controller.get_preview_data()["data"]["storage"] == "scratch_memmap"
    root = Path(str(controller.session.scratch.status()["session_directory"]))
    monkeypatch.undo()
    controller._headless_preview = None
    del preview
    gc.collect()
    controller.session.scratch.close()
    assert not root.exists()


@pytest.mark.parametrize("fail", [False, True])
def test_large_preview_arrays_are_written_exactly_or_released(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fail: bool
) -> None:
    import gc

    import numpy as np

    from scientific_raw.gui import preview_service

    monkeypatch.setattr(scratch, "configured_directory", lambda: tmp_path)
    session = scratch.ScratchSession()
    linear = np.random.default_rng(4).random((1001, 997, 3)).astype(np.float32)
    assert linear.nbytes >= preview_service._MAPPED_WRITE_BYTES
    preview = preview_service.PreviewResult(
        np.zeros((2, 2, 3), np.uint8), linear.copy(), 0, 0, False
    )
    if fail:
        def _no_space(*args: object, **kwargs: object) -> None:
            raise OSError("disk full")

        monkeypatch.setattr(np.lib.format, "open_memmap", _no_space)
        monkeypatch.setattr(np, "save", _no_space)
        with pytest.raises(OSError, match="disk full"):
            preview_service.store_preview_on_disk(preview, session)
        assert session.status()["active_previews"] == 0
    else:
        stored = preview_service.store_preview_on_disk(preview, session)
        assert isinstance(stored.linear_rgb, np.memmap) and not stored.linear_rgb.flags.writeable
        np.testing.assert_array_equal(stored.linear_rgb, linear)
        del stored, preview
        gc.collect()
    session.close()
