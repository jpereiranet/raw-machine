"""Synthetic opt-in CFA-NLM pipeline checks; no physical validation claim."""

from pathlib import Path

import numpy as np
import pytest

from scientific_raw.cli.main import _build_parser
from scientific_raw.core import (
    CoordinateSystem,
    Domain,
    Geometry,
    ImageBuffer,
    Layout,
    RawFrame,
    ScientificRawError,
    SensorMetadata,
    SignalDescriptor,
    WhiteBalanceState,
)
from scientific_raw.execution.cancellation import CancellationToken
from scientific_raw.measurement.chart_geometry import PatchRegion
from scientific_raw.measurement.regions import Region
from scientific_raw.workflows import develop_frame_service

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "manifests" / "calibration_raw.json"


def test_cli_noise_flags_are_explicit():
    args = _build_parser().parse_args(
        ["develop", "input.nef", "--output", "out.tif", "--denoise", "--denoise-strength", "0.2"]
    )
    assert args.denoise is True
    assert args.denoise_strength == 0.2


def frame() -> RawFrame:
    rng = np.random.default_rng(42)
    data = (0.4 + rng.normal(0, 0.02, (64, 64))) * 3827.0
    desc = SignalDescriptor(
        domain=Domain.DECODED_CFA_DN,
        layout=Layout.BAYER,
        channels=("R", "G1", "G2", "B"),
        unit="DN",
        encoding="raw_native",
        white_balance_state=WhiteBalanceState.UNBALANCED,
        coordinate_system=CoordinateSystem.RAW_VISIBLE,
        geometry=Geometry(visible_size=(64, 64)),
        dtype="float64",
    )
    sensor = SensorMetadata(
        camera_model="NIKON CORPORATION NIKON D90",
        cfa_pattern="GBRG",
        black_level_per_plane=dict.fromkeys(("R", "G1", "G2", "B"), 0.0),
        white_level_per_plane=dict.fromkeys(("R", "G1", "G2", "B"), 3827.0),
    )
    return RawFrame(
        ImageBuffer(data, desc),
        sensor,
        source_sha256="acd70bbbabd0b109c03e01603058969f164ae962196af606d1867ce66dcb8053",
    )


def test_pipeline_zero_auto_bypass_and_manual_noise(tmp_path):
    raw = frame()
    baseline, _, _ = develop_frame_service(
        raw, "GBRG", output_path=tmp_path / "base.tif", manifest_path=FIXTURE, mode="standard"
    )
    off, report_off, _ = develop_frame_service(
        raw,
        "GBRG",
        output_path=tmp_path / "off.tif",
        manifest_path=FIXTURE,
        mode="standard",
        noise_options={"enabled": True, "authorized": True, "strength": 0.0},
    )
    np.testing.assert_array_equal(off.data, baseline.data)
    assert not any(step.operator_id == "noise.cfa_nlm" for step in report_off.steps)
    auto, report_auto, _ = develop_frame_service(
        raw,
        "GBRG",
        output_path=tmp_path / "auto.tif",
        manifest_path=FIXTURE,
        mode="standard",
        noise_options={"enabled": True, "authorized": True, "strength": 0.3},
    )
    np.testing.assert_array_equal(auto.data, baseline.data)
    auto_step = next(step for step in report_auto.steps if step.operator_id == "noise.cfa_nlm")
    assert auto_step.diagnostics["status"] == "bypass"
    assert [a["source"] for a in auto_step.diagnostics["source_attempts"]][0] == "manifest"
    manual = {
        "model_type": "gaussian_constant",
        "channels": {
            p: {"variance": 0.0004, "usable_range": [0.01, 0.9]} for p in ("R", "G1", "G2", "B")
        },
    }
    patch = PatchRegion(
        "P1",
        Region(4, 4, 28, 28),
        Region(8, 8, 56, 56),
        raw_selection=np.ones((48, 48), dtype=bool),
    )
    _, chart_report, _ = develop_frame_service(
        raw,
        "GBRG",
        output_path=tmp_path / "chart-auto.tif",
        manifest_path=FIXTURE,
        mode="standard",
        noise_options={"enabled": True, "authorized": True, "source": "CHART"},
        noise_chart_regions=(patch,),
        noise_chart_capture_sha256=raw.source_sha256,
    )
    chart_step = next(s for s in chart_report.steps if s.operator_id == "noise.cfa_nlm")
    assert chart_step.diagnostics["status"] == "bypass"
    assert chart_step.diagnostics["source_attempts"][0]["source"] == "chart_current"
    assert "R" in chart_step.diagnostics["source_attempts"][0]["diagnostic"]["channels"]
    out, report, _ = develop_frame_service(
        raw,
        "GBRG",
        output_path=tmp_path / "manual.tif",
        manifest_path=FIXTURE,
        mode="standard",
        noise_chart_regions=(patch,),
        noise_chart_capture_sha256=raw.source_sha256,
        noise_options={
            "enabled": True,
            "authorized": True,
            "source": "MANUAL",
            "manual_model": manual,
            "strength": 0.5,
            "search_radius_raw": 4,
        },
    )
    step = next(s for s in report.steps if s.operator_id == "noise.cfa_nlm")
    assert step.diagnostics["status"] == "applied"
    assert step.diagnostics["source"] == "user_supplied"
    assert len(step.diagnostics["model_sha256"]) == 64
    assert step.diagnostics["chart_comparison"]["patches"][0]["patch_id"] == "P1"
    assert all(
        v["count"] == 24 * 24
        for v in step.diagnostics["chart_comparison"]["patches"][0]["channels"].values()
    )
    assert len(step.resolved_params["chart_roi_sha256"]) == 64
    assert "NOISE_USER_SUPPLIED_NOT_VALIDATED" in report.warnings
    assert "cfa_denoising" in report.applied_corrections
    assert not np.array_equal(out.data, baseline.data)
    tiled, tile_report, _ = develop_frame_service(
        raw,
        "GBRG",
        output_path=tmp_path / "tiled.tif",
        manifest_path=FIXTURE,
        mode="standard",
        noise_options={
            "enabled": True,
            "authorized": True,
            "source": "MANUAL",
            "manual_model": manual,
            "strength": 0.5,
            "search_radius_raw": 4,
            "force_tiles": True,
            "tile_size_raw": (16, 18),
        },
    )
    np.testing.assert_allclose(tiled.data, out.data, rtol=0, atol=1e-10)
    tile_step = next(s for s in tile_report.steps if s.operator_id == "noise.cfa_nlm")
    assert tile_step.diagnostics["tiling"]["tile_count"] > 1


def test_strict_mode_never_denoises(tmp_path):
    output = tmp_path / "strict.tif"
    with pytest.raises(ScientificRawError, match="requires standard"):
        develop_frame_service(
            frame(),
            "GBRG",
            output_path=output,
            manifest_path=FIXTURE,
            noise_options={"enabled": True, "authorized": True},
        )
    assert not output.exists()
    _, report, _ = develop_frame_service(
        frame(),
        "GBRG",
        output_path=output,
        manifest_path=FIXTURE,
        noise_options={"enabled": True, "authorized": True, "strength": 0.0},
    )
    assert not any(step.operator_id == "noise.cfa_nlm" for step in report.steps)


def test_pipeline_denoise_requires_explicit_authorization_and_float64(tmp_path):
    raw = frame()
    with pytest.raises(ScientificRawError, match="explicit authorization"):
        develop_frame_service(
            raw,
            "GBRG",
            output_path=tmp_path / "x.tif",
            manifest_path=FIXTURE,
            mode="standard",
            noise_options={"enabled": True},
        )
    with pytest.raises(ScientificRawError, match="requires float64"):
        develop_frame_service(
            raw,
            "GBRG",
            output_path=tmp_path / "y.tif",
            manifest_path=FIXTURE,
            mode="standard",
            target_dtype="float32",
            noise_options={"enabled": True, "authorized": True},
        )
    with pytest.raises(ScientificRawError, match="strength"):
        develop_frame_service(
            raw,
            "GBRG",
            output_path=tmp_path / "z.tif",
            manifest_path=FIXTURE,
            mode="standard",
            noise_options={"enabled": True, "strength": False},
        )
    manual = {
        "model_type": "gaussian_constant",
        "channels": {
            p: {"variance": 0.0004, "usable_range": [0.01, 0.9]} for p in ("R", "G1", "G2", "B")
        },
    }
    output = tmp_path / "over-budget.tif"
    with pytest.raises(ScientificRawError, match="budget"):
        develop_frame_service(
            raw,
            "GBRG",
            output_path=output,
            manifest_path=FIXTURE,
            mode="standard",
            noise_options={
                "enabled": True,
                "authorized": True,
                "source": "MANUAL",
                "manual_model": manual,
                "max_pixels": 1,
            },
        )
    assert not output.exists()
    token = CancellationToken()
    token.cancel()
    cancelled = tmp_path / "cancelled.tif"
    with pytest.raises(ScientificRawError, match="cancelled"):
        develop_frame_service(
            raw,
            "GBRG",
            output_path=cancelled,
            manifest_path=FIXTURE,
            mode="standard",
            noise_options={
                "enabled": True,
                "authorized": True,
                "source": "MANUAL",
                "manual_model": manual,
            },
            noise_cancellation_token=token,
        )
    assert not cancelled.exists()
