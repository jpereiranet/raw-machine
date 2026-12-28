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


def test_collect_defers_oserror_without_masking_and_retries_later(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import shutil

    monkeypatch.setattr(scratch, "configured_directory", lambda: tmp_path)
    session = scratch.ScratchSession()
    orig_rmtree = shutil.rmtree
    blocked_paths: set[Path] = set()

    def selective_rmtree(path: object, *args: object, **kwargs: object) -> None:
        p = Path(str(path))
        if p in blocked_paths:
            raise PermissionError(f"locked: {p.name}")
        orig_rmtree(path, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(scratch.shutil, "rmtree", selective_rmtree)

    # Error during rmtree in lease().__exit__ must not mask job exception or result.
    with pytest.raises(RuntimeError, match="original job failure"):
        with session.lease() as work:
            capture = work.parent
            blocked_paths.add(capture)
            session.rotate()
            raise RuntimeError("original job failure")

    assert capture.exists()
    assert capture in session._retired
    errors = session.status()["cleanup_errors"]
    assert isinstance(errors, list) and any(capture.name in err for err in errors)

    # Once unlocked, a subsequent close/rotate retries cleanup and clears errors.
    blocked_paths.clear()
    session.close()
    assert not capture.exists()
    assert session._retired == set()
    assert session.status()["cleanup_errors"] == []


def test_close_preserves_owner_lock_when_root_entry_locked_and_retries(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(scratch, "configured_directory", lambda: tmp_path)
    session = scratch.ScratchSession()
    with session.lease() as work:
        root = work.parent.parent
    stray = root / "locked.tmp"
    stray.write_bytes(b"busy")

    orig_unlink = Path.unlink

    def blocked_unlink(self_path: Path, *args: object, **kwargs: object) -> None:
        if self_path == stray:
            raise PermissionError("busy file")
        orig_unlink(self_path, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", blocked_unlink)
    session.close()
    assert root.exists()
    assert (root / scratch._OWNER_FILE).is_file()
    errors = session.status()["cleanup_errors"]
    assert isinstance(errors, list) and any("locked.tmp" in err for err in errors)

    monkeypatch.undo()
    session.close()
    assert not root.exists()
    assert session.status()["cleanup_errors"] == []


@pytest.mark.parametrize(
    "raw_content",
    [
        "{not-valid-json",
        "[]",
        '{"scratch_directory": 12345}',
        '{"scratch_directory": "   "}',
    ],
)
def test_corrupt_preferences_fall_back_to_default_with_warning_and_repair(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, raw_content: str
) -> None:
    import tempfile

    from scientific_raw.mcp.controller import ScientificRawAgentController
    from scientific_raw.mcp.server import build_default_registry

    fake_temp = tmp_path / "sys_temp"
    fake_temp.mkdir()
    monkeypatch.setattr(tempfile, "gettempdir", lambda: str(fake_temp))
    settings = tmp_path / "config" / "settings.json"
    settings.parent.mkdir(parents=True)
    settings.write_text(raw_content, encoding="utf-8")
    monkeypatch.setattr(scratch, "settings_path", lambda: settings)

    expected_default = scratch.default_directory()
    with pytest.warns(RuntimeWarning, match="Preferencias temporales"):
        assert scratch.configured_directory() == expected_default

    assert scratch.recover_abandoned_sessions() == []
    assert scratch.consume_fallback_warning() is not None

    session = scratch.ScratchSession()
    try:
        with pytest.warns(RuntimeWarning, match="Preferencias temporales"):
            with session.lease() as work:
                assert work.is_relative_to(expected_default)
        status = session.status()
        assert status["effective_directory"] == str(expected_default)
        assert isinstance(status["fallback_warning"], str) and status["fallback_warning"]

        ctrl = ScientificRawAgentController()
        ctrl.session.scratch = session
        reg = build_default_registry(ctrl)
        mcp_res = reg.call_tool("get_scratch_settings", {})
        assert mcp_res["ok"] is True
        assert mcp_res["warnings"]
        assert mcp_res["data"]["effective_directory"] == str(expected_default)
    finally:
        session.close()

    # Repair corrupt settings.json by saving a valid directory
    repaired = tmp_path / "repaired_scratch"
    repaired.mkdir()
    info = scratch.save_directory(repaired)
    assert info["directory"] == str(repaired.resolve())
    assert scratch.configured_directory() == repaired.resolve()


def test_missing_configured_directory_falls_back_to_default_for_sessions_and_gui(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import tempfile

    from scientific_raw.gui.main_window import ScientificRawMainWindow
    from scientific_raw.mcp.controller import ScientificRawAgentController
    from scientific_raw.mcp.server import build_default_registry

    fake_temp = tmp_path / "sys_temp"
    fake_temp.mkdir()
    monkeypatch.setattr(tempfile, "gettempdir", lambda: str(fake_temp))
    settings = tmp_path / "config" / "settings.json"
    monkeypatch.setattr(scratch, "settings_path", lambda: settings)

    configured = tmp_path / "removable_drive" / "scratch"
    configured.mkdir(parents=True)
    scratch.save_directory(configured)
    configured.rmdir()

    expected_default = scratch.default_directory()
    with pytest.raises((FileNotFoundError, OSError)):
        scratch.validate_directory(configured)

    session = scratch.ScratchSession()
    try:
        with pytest.warns(RuntimeWarning, match="no está disponible"):
            with session.lease() as work:
                assert work.is_relative_to(expected_default)
                assert work.is_dir()
        status = session.status()
        assert status["directory"] == str(configured.resolve(strict=False))
        assert status["effective_directory"] == str(expected_default)
        assert isinstance(status["fallback_warning"], str)
        assert "no está disponible" in status["fallback_warning"]

        ctrl = ScientificRawAgentController()
        ctrl.session.scratch = session
        reg = build_default_registry(ctrl)
        mcp_res = reg.call_tool("get_scratch_settings", {})
        assert mcp_res["ok"] is True
        assert mcp_res["data"]["availability_error"]
        assert mcp_res["data"]["effective_directory"] == str(expected_default)
        assert mcp_res["warnings"]
    finally:
        session.close()

    with pytest.warns(RuntimeWarning, match="no está disponible"):
        win = ScientificRawMainWindow()
    try:
        log_text = win.log_view.toPlainText()
        assert str(configured.name) in log_text or "Temporary directory unavailable" in log_text
    finally:
        win.close()


def test_lock_file_contention_retries_with_lk_nblck_and_times_out_cleanly(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import errno
    import threading
    import time

    lock_path = tmp_path / ".guard.lock"
    lock_path.write_bytes(b"1")

    if hasattr(scratch, "_is_windows_lock_contention"):
        assert scratch._is_windows_lock_contention(PermissionError(errno.EACCES, "denied"))
        assert scratch._is_windows_lock_contention(OSError(errno.EDEADLK, "deadlock"))

    import os

    if os.name != "nt":
        pytest.skip("Windows msvcrt locking contention test")

    import msvcrt

    # 1. Real two-handle contention: blocking acquires immediately after release (< 1s).
    with lock_path.open("r+b") as holder, lock_path.open("r+b") as contender:
        assert scratch._lock_file(holder, blocking=False) is True
        assert scratch._lock_file(contender, blocking=False) is False
        with pytest.raises(TimeoutError):
            scratch._lock_file(contender, blocking=True, timeout=0.05)

        def _release_soon() -> None:
            time.sleep(0.05)
            scratch._unlock_file(holder)

        t0 = time.monotonic()
        releaser = threading.Thread(target=_release_soon)
        releaser.start()
        try:
            assert scratch._lock_file(contender, blocking=True, timeout=2.0) is True
        finally:
            releaser.join(timeout=2.0)
        elapsed = time.monotonic() - t0
        assert elapsed < 0.8
        scratch._unlock_file(contender)

    # 2. Verify >10 contention retries use LK_NBLCK (never LK_LOCK) and succeed,
    #    while non-contention OSError (e.g., EBADF) fails fast.
    modes_seen: list[int] = []
    attempts = 0
    real_locking = msvcrt.locking

    def _contended_locking(fd: int, mode: int, nbytes: int) -> None:
        nonlocal attempts
        modes_seen.append(mode)
        if mode != msvcrt.LK_UNLCK and attempts < 14:
            attempts += 1
            raise PermissionError(errno.EACCES, "busy")
        real_locking(fd, mode, nbytes)

    monkeypatch.setattr(msvcrt, "locking", _contended_locking)
    monkeypatch.setattr(time, "sleep", lambda _s: None)
    with lock_path.open("r+b") as stream:
        assert scratch._lock_file(stream, blocking=True, timeout=2.0) is True
        assert attempts == 14
        assert msvcrt.LK_LOCK not in modes_seen
        assert all(m == msvcrt.LK_NBLCK for m in modes_seen)
        scratch._unlock_file(stream)

    def _ebadf_locking(fd: int, mode: int, nbytes: int) -> None:
        raise OSError(errno.EBADF, "bad file descriptor")

    monkeypatch.setattr(msvcrt, "locking", _ebadf_locking)
    with lock_path.open("r+b") as stream:
        with pytest.raises(OSError) as exc_info:
            scratch._lock_file(stream, blocking=True, timeout=5.0)
        assert exc_info.value.errno == errno.EBADF
