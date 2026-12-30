"""Unit/integration tests for CLI batch subcommand and MCP batch_* tools (B3)."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from scientific_raw.cli.main import main as cli_main
from scientific_raw.core.buffers import ImageBuffer, RawFrame
from scientific_raw.core.domains import CoordinateSystem, Domain, Layout, WhiteBalanceState
from scientific_raw.core.metadata import CaptureMetadata, Geometry, SensorMetadata, SignalDescriptor
from scientific_raw.decoders.rawpy_adapter import RawInspectionReport
from scientific_raw.mcp import (
    McpProtocolHandler,
    McpServerConfig,
    ScientificRawAgentController,
    build_default_registry,
)
from scientific_raw.provenance.develop_recipe import create_recipe, write_recipe


def _default_recipe_parameters() -> dict[str, Any]:
    return {
        "mode": "strict",
        "wb_mode": "evaluator",
        "apply_hue_sat_map": False,
        "apply_look_table": False,
        "apply_tone_curve": False,
        "demosaicing": "bilinear",
        "demosaicing_params": {},
        "denoise_radius": 10,
        "denoise_strength": 0.3,
        "denoise_h": 0.8,
        "denoise_patch_size": 5,
        "denoise_source": "AUTO",
        "denoise_backend": "cpu",
        "denoise_sigma_r": 0.0,
        "denoise_sigma_g1": 0.0,
        "denoise_sigma_g2": 0.0,
        "denoise_sigma_b": 0.0,
        "denoise_signal_min": 0.0,
        "denoise_signal_max": 1.0,
        "lca_enabled": False,
        "lca_domain": "cfa",
        "exposure_ev": 0.0,
        "target_dtype": "float64",
        "output_format": "tiff",
        "color_space": "xyz_d50",
        "encoding": "float32",
        "jpeg_quality": 95,
        "export_report_json": True,
    }


def _setup_synthetic_batch(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> tuple[Path, Path, Path]:
    fixture = (
        Path(__file__).resolve().parents[1] / "fixtures" / "manifests" / "calibration_raw.json"
    )
    manifest_bytes = fixture.read_bytes()
    manifest = json.loads(manifest_bytes.decode("utf-8"))
    source_sha = manifest["source_capture"]["sha256"]

    in_dir = tmp_path / "raws"
    in_dir.mkdir()
    raw1 = in_dir / "img_01.nef"
    raw2 = in_dir / "img_02.nef"
    raw1.write_bytes(b"RAW1")
    raw2.write_bytes(b"RAW2")

    def _frame(sha: str) -> RawFrame:
        cfa = np.full((16, 24), 1000, dtype=np.uint16)
        desc = SignalDescriptor(
            domain=Domain.DECODED_CFA_DN,
            layout=Layout.BAYER,
            channels=("R", "G1", "G2", "B"),
            unit="DN",
            encoding="raw_native",
            white_balance_state=WhiteBalanceState.UNBALANCED,
            coordinate_system=CoordinateSystem.RAW_VISIBLE,
            geometry=Geometry(visible_size=(24, 16)),
            dtype="uint16",
        )
        return RawFrame(
            buffer=ImageBuffer(data=cfa, descriptor=desc, applied_operations=("raw.decode@1.0.0",)),
            sensor=SensorMetadata(
                camera_make="NIKON CORPORATION",
                camera_model="NIKON D90",
                cfa_pattern="RGGB",
                cfa_planes=("R", "G1", "G2", "B"),
                black_level_per_plane={"R": 100.0, "G1": 100.0, "G2": 100.0, "B": 100.0},
                white_level_per_plane={"R": 4095.0, "G1": 4095.0, "G2": 4095.0, "B": 4095.0},
            ),
            capture=CaptureMetadata(iso=200.0, exposure_time_s=0.01, aperture_f_number=5.6),
            source_sha256=sha,
        )

    frames = {
        raw1: _frame(source_sha),
        raw2: _frame(hashlib.sha256(b"RAW2").hexdigest()),
    }

    def fake_inspect(path: Path) -> RawInspectionReport:
        fr = frames[Path(path)]
        return RawInspectionReport(
            file_name=Path(path).name,
            file_sha256=fr.source_sha256 or "",
            capture=fr.capture,
            capture_metadata_sources={"iso": "rawpy_libraw"},
            camera_make=fr.sensor.camera_make,
            camera_model=fr.sensor.camera_model,
            rawpy_version="0.28.0",
            libraw_version="0.21.0",
            raw_type="bayer",
            layout=Layout.BAYER,
            color_desc="RGBG",
            num_colors=3,
            cfa_pattern_visible=(("R", "G1"), ("G2", "B")),
            cfa_pattern_string="RGGB",
            geometry=fr.buffer.descriptor.geometry,
            black_level_per_plane=fr.sensor.black_level_per_plane,
            white_level_per_plane=fr.sensor.white_level_per_plane,
            camera_whitebalance=(2.0, 1.0, 1.5, 1.0),
        )

    class FakeDecoder:
        def decode(self, path: Path, **_kwargs: object) -> RawFrame:
            return frames[Path(path)]

    monkeypatch.setattr("scientific_raw.batch.runner.inspect_raw_service", fake_inspect)
    monkeypatch.setattr("scientific_raw.workflows.pipeline.inspect_raw_service", fake_inspect)
    monkeypatch.setattr("scientific_raw.workflows.pipeline.RawPyDecoder", FakeDecoder)

    recipe_path = tmp_path / "batch.recipe"
    recipe = create_recipe(
        manifest_bytes,
        _default_recipe_parameters(),
        {
            "neutral": None,
            "tone_nodes": None,
            "exposure_gain": None,
            "wb_evidence": None,
            "tone_evidence": None,
        },
    )
    write_recipe(recipe_path, recipe)
    return recipe_path, in_dir, tmp_path / "out"


def test_cli_batch_spec_audit_and_flag_execution(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    recipe_path, in_dir, out_dir = _setup_synthetic_batch(monkeypatch, tmp_path)
    spec_path = tmp_path / "job.json"
    spec_path.write_text(
        json.dumps(
            {
                "recipe_path": str(recipe_path),
                "input": {"directory": str(in_dir)},
                "output": {"directory": str(out_dir), "format": "tiff", "color_space": "xyz_d50"},
                "proxy": {"enabled": True, "resolution_mode": "match_1to1"},
                "policy": {
                    "accept_capture_deviations": True,
                    "on_mismatch": "authorize_same_camera",
                },
            }
        ),
        encoding="utf-8",
    )

    rc_audit = cli_main(["batch", "--spec", str(spec_path), "--audit-only"])
    assert rc_audit == 0
    audit_out = json.loads(capsys.readouterr().out)
    assert audit_out["total_files"] == 2
    assert audit_out["process_count"] == 2

    rc_run = cli_main(
        [
            "batch",
            str(recipe_path),
            "--input-dir",
            str(in_dir),
            "--output-dir",
            str(out_dir),
            "--proxy-1to1",
            "--accept-deviations",
            "--on-mismatch",
            "authorize_same_camera",
        ]
    )
    assert rc_run == 0
    run_out = json.loads(capsys.readouterr().out)
    assert run_out["status"] == "completed"
    assert run_out["counts"]["succeeded"] == 2
    assert (out_dir / "batch_manifest.json").is_file()
    assert (out_dir / "proxies" / "img_02.jpg").is_file()


def test_mcp_batch_tools_and_independence_from_task_coordinator(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    recipe_path, in_dir, out_dir = _setup_synthetic_batch(monkeypatch, tmp_path)
    ctrl = ScientificRawAgentController()
    reg = build_default_registry(ctrl)
    proto = McpProtocolHandler(reg, McpServerConfig())

    # Simulate an active single-frame task in TaskCoordinator; batch tools must NOT be blocked!
    tid = ctrl.session.tasks.begin("Preview active")
    assert tid is not None

    job_spec = {
        "recipe_path": str(recipe_path),
        "input": {"directory": str(in_dir)},
        "output": {"directory": str(out_dir), "format": "tiff", "color_space": "xyz_d50"},
        "proxy": {"enabled": True, "resolution_mode": "match_1to1"},
        "policy": {"accept_capture_deviations": True, "on_mismatch": "authorize_same_camera"},
    }
    audit_res = reg.call_tool("audit_batch_job", {"job_spec": job_spec})
    assert audit_res["data"]["process_count"] == 2

    start_res = reg.call_tool("start_batch_job", {"job_spec": job_spec})
    batch_id = start_res["data"]["batch_id"]
    assert start_res["data"]["status"] == "running"

    assert ctrl.batch_manager.wait_for_done(timeout_s=15.0)
    status_res = reg.call_tool("get_batch_status", {"batch_id": batch_id})
    assert status_res["data"]["requested"]["status"] == "completed"
    assert status_res["data"]["manifest_counts"]["succeeded"] == 2

    # Check resource raw-machine://batch/status and stdio tools/list
    mime, res_payload = reg.read_resource("raw-machine://batch/status")
    assert mime == "application/json"
    assert res_payload["data"]["last"]["batch_id"] == batch_id

    list_resp = proto.handle_payload({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    tool_names = {t["name"] for t in list_resp["result"]["tools"]}
    assert {"audit_batch_job", "start_batch_job", "get_batch_status", "cancel_batch_job"}.issubset(
        tool_names
    )
    ctrl.session.tasks.finish(tid)


def test_batch_scratch_directory_propagates_and_warns_on_fallback_in_mcp_and_gui(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication, QDialog

    from scientific_raw import scratch
    from scientific_raw.gui.main_window import ScientificRawMainWindow

    recipe_path, in_dir, out_dir = _setup_synthetic_batch(monkeypatch, tmp_path)
    scratch_dir = tmp_path / "fast_scratch"
    scratch_dir.mkdir()
    settings = tmp_path / "settings.json"
    monkeypatch.setattr(scratch, "settings_path", lambda: settings)
    scratch.save_directory(scratch_dir)

    ctrl = ScientificRawAgentController()
    reg = build_default_registry(ctrl)
    seen_scratch_dirs: list[Path | None] = []
    orig_start_job = ctrl.batch_manager.start_job

    def _recording_start_job(spec: Any, **kwargs: Any) -> Any:
        seen_scratch_dirs.append(kwargs.get("scratch_directory"))
        return orig_start_job(spec, **kwargs)

    monkeypatch.setattr(ctrl.batch_manager, "start_job", _recording_start_job)

    job_spec = {
        "recipe_path": str(recipe_path),
        "input": {"directory": str(in_dir)},
        "output": {"directory": str(out_dir), "format": "tiff", "color_space": "xyz_d50"},
        "policy": {"accept_capture_deviations": True, "on_mismatch": "authorize_same_camera"},
    }
    res_ok = reg.call_tool("start_batch_job", {"job_spec": job_spec})
    assert res_ok["warnings"] == []
    assert seen_scratch_dirs[-1] == scratch_dir.resolve()
    assert ctrl.batch_manager.wait_for_done(timeout_s=15.0)

    # Simulate total scratch unavailability: must fall back to None with explicit warning.
    def _fail_directory(_self: object) -> Path:
        raise OSError("scratch read-only")

    monkeypatch.setattr(scratch.ScratchSession, "directory", property(_fail_directory))
    with pytest.warns(RuntimeWarning, match="output directory"):
        res_warn = reg.call_tool("start_batch_job", {"job_spec": job_spec})
    assert seen_scratch_dirs[-1] is None
    assert len(res_warn["warnings"]) == 1
    assert "output directory" in res_warn["warnings"][0]
    assert ctrl.batch_manager.wait_for_done(timeout_s=15.0)

    # Verify GUI _open_batch_dialog surfaces the same fallback warning instead of silent None.
    app = QApplication.instance() or QApplication([])
    win = ScientificRawMainWindow()
    try:
        from scientific_raw.batch.schemas import BatchJobSpec

        parsed_spec = BatchJobSpec.model_validate(job_spec)

        class _AcceptedBatchDialog:
            def __init__(self, _state: object, parent: object = None) -> None:
                self.accepted_spec = parsed_spec

            def exec(self) -> int:
                return int(QDialog.DialogCode.Accepted)

        gui_scratch_dirs: list[Path | None] = []
        orig_gui_start = win.mcp_bridge.controller.batch_manager.start_job

        def _recording_gui_start(spec: Any, **kwargs: Any) -> Any:
            gui_scratch_dirs.append(kwargs.get("scratch_directory"))
            return orig_gui_start(spec, **kwargs)

        monkeypatch.setattr(
            "scientific_raw.gui.batch_dialog.BatchConfigDialog", _AcceptedBatchDialog
        )
        monkeypatch.setattr(
            win.mcp_bridge.controller.batch_manager, "start_job", _recording_gui_start
        )
        with pytest.warns(RuntimeWarning, match="output directory"):
            win._open_batch_dialog()
        assert gui_scratch_dirs == [None]
        assert "output directory" in win.warnings_view.toPlainText()
        assert win.mcp_bridge.controller.batch_manager.wait_for_done(timeout_s=15.0)
        app.processEvents()
    finally:
        win.close()


def test_batch_job_manager_logs_listener_failures_and_continues_notifying(
    caplog: pytest.LogCaptureFixture,
) -> None:
    import logging

    from scientific_raw.batch.manager import BatchJobManager
    from scientific_raw.batch.schemas import BatchProgressSnapshot

    mgr = BatchJobManager()
    delivered: list[str] = []

    def _broken_listener(_snap: BatchProgressSnapshot) -> None:
        raise RuntimeError("listener exploded")

    def _healthy_listener(snap: BatchProgressSnapshot) -> None:
        delivered.append(snap.batch_id)

    mgr.add_listener(_broken_listener)
    mgr.add_listener(_healthy_listener)

    snap = BatchProgressSnapshot(
        batch_id="batch12345",
        status="running",
        started_utc="2026-12-28T00:00:00Z",
        manifest_path="out/batch_manifest.json",
    )
    with caplog.at_level(logging.WARNING, logger="scientific_raw.batch.manager"):
        mgr._notify(snap)

    assert delivered == ["batch12345"]
    assert any("Failed to notify a listener" in rec.message for rec in caplog.records)
