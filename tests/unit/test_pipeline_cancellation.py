"""Tests for M0-6: cooperative CancellationToken propagation across pipeline and batch."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from scientific_raw.batch import (
    BatchInputSpec,
    BatchJobSpec,
    BatchOutputSpec,
    BatchPolicySpec,
    run_batch,
)
from scientific_raw.color.operators import DcpTransformOperator
from scientific_raw.core.buffers import ImageBuffer, RawFrame
from scientific_raw.core.domains import CoordinateSystem, Domain, Layout, WhiteBalanceState
from scientific_raw.core.errors import ErrorCode, ScientificRawError
from scientific_raw.core.metadata import CaptureMetadata, Geometry, SensorMetadata, SignalDescriptor
from scientific_raw.decoders.rawpy_adapter import RawInspectionReport
from scientific_raw.execution.cancellation import CancellationToken
from scientific_raw.provenance.develop_recipe import create_recipe, write_recipe
from scientific_raw.reconstruction.demosaicing import BAYER_PATTERNS, remosaic_rgb_to_bayer
from scientific_raw.reconstruction.demosaicing import operators as demosaic_ops
from scientific_raw.workflows.pipeline import develop_frame_service


def _synthetic_frame(source_sha256: str) -> RawFrame:
    gt = np.full((32, 32, 3), 0.5 * 3827.0, dtype=np.float64)
    cfa = remosaic_rgb_to_bayer(gt, BAYER_PATTERNS["GBRG"])
    desc = SignalDescriptor(
        domain=Domain.DECODED_CFA_DN,
        layout=Layout.BAYER,
        channels=("R", "G1", "G2", "B"),
        unit="DN",
        encoding="raw_native",
        white_balance_state=WhiteBalanceState.UNBALANCED,
        coordinate_system=CoordinateSystem.RAW_VISIBLE,
        geometry=Geometry(visible_size=(32, 32)),
        dtype="float64",
    )
    sensor = SensorMetadata(
        camera_make="NIKON CORPORATION",
        camera_model="NIKON D90",
        cfa_pattern="GBRG",
        cfa_planes=("R", "G1", "G2", "B"),
        black_level_per_plane={"R": 0.0, "G1": 0.0, "G2": 0.0, "B": 0.0},
        white_level_per_plane={"R": 3827.0, "G1": 3827.0, "G2": 3827.0, "B": 3827.0},
    )
    return RawFrame(
        buffer=ImageBuffer(data=cfa, descriptor=desc),
        sensor=sensor,
        capture=CaptureMetadata(iso=200.0, exposure_time_s=0.01, aperture_f_number=5.6),
        source_sha256=source_sha256,
    )


def test_develop_frame_cancels_during_demosaic_and_skips_downstream(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    fixture = (
        Path(__file__).resolve().parents[1] / "fixtures" / "manifests" / "calibration_raw.json"
    )
    source_sha = json.loads(fixture.read_text(encoding="utf-8"))["source_capture"]["sha256"]
    frame = _synthetic_frame(source_sha)
    token = CancellationToken()

    orig_malvar = demosaic_ops.demosaic_malvar2004
    dcp_called = False
    orig_dcp = DcpTransformOperator.execute

    def cancel_in_demosaic(
        cfa: np.ndarray,
        pattern: tuple[tuple[str, str], tuple[str, str]],
        *,
        dtype: str = "float64",
    ) -> np.ndarray:
        token.cancel()
        return orig_malvar(cfa, pattern, dtype=dtype)

    def spy_dcp(self: DcpTransformOperator, *args: Any, **kwargs: Any) -> Any:
        nonlocal dcp_called
        dcp_called = True
        return orig_dcp(self, *args, **kwargs)

    monkeypatch.setattr(demosaic_ops, "demosaic_malvar2004", cancel_in_demosaic)
    monkeypatch.setattr(DcpTransformOperator, "execute", spy_dcp)

    out_path = tmp_path / "cancelled.tif"
    with pytest.raises(ScientificRawError) as exc_info:
        develop_frame_service(
            frame,
            "GBRG",
            output_path=out_path,
            manifest_path=fixture,
            demosaicing="malvar2004",
            cancellation_token=token,
        )

    assert exc_info.value.code == ErrorCode.CANCELLED
    assert dcp_called is False
    assert not out_path.exists()


def test_develop_frame_cancels_between_master_and_proxy_branch(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    fixture = (
        Path(__file__).resolve().parents[1] / "fixtures" / "manifests" / "calibration_raw.json"
    )
    source_sha = json.loads(fixture.read_text(encoding="utf-8"))["source_capture"]["sha256"]
    frame = _synthetic_frame(source_sha)
    token = CancellationToken()

    orig_dcp = DcpTransformOperator.execute

    def cancel_after_dcp(self: DcpTransformOperator, *args: Any, **kwargs: Any) -> Any:
        res = orig_dcp(self, *args, **kwargs)
        token.cancel()
        return res

    monkeypatch.setattr(DcpTransformOperator, "execute", cancel_after_dcp)

    master_path = tmp_path / "master.tif"
    proxy_path = tmp_path / "proxies" / "master.jpg"
    with pytest.raises(ScientificRawError) as exc_info:
        develop_frame_service(
            frame,
            "GBRG",
            output_path=master_path,
            manifest_path=fixture,
            demosaicing="bilinear",
            proxy_options={
                "enabled": True,
                "output_path": str(proxy_path),
                "resolution_mode": "match_1to1",
            },
            cancellation_token=token,
        )

    assert exc_info.value.code == ErrorCode.CANCELLED
    assert not master_path.exists()
    assert not proxy_path.exists()


def test_batch_cancellation_mid_develop_marks_cancelled_not_failed(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    fixture = (
        Path(__file__).resolve().parents[1] / "fixtures" / "manifests" / "calibration_raw.json"
    )
    manifest_bytes = fixture.read_bytes()
    source_sha = json.loads(manifest_bytes.decode("utf-8"))["source_capture"]["sha256"]

    in_dir = tmp_path / "raws"
    in_dir.mkdir()
    raw1 = in_dir / "shot_01.nef"
    raw2 = in_dir / "shot_02.nef"
    raw1.write_bytes(b"RAW1")
    raw2.write_bytes(b"RAW2")

    frames = {
        raw1: _synthetic_frame(source_sha),
        raw2: _synthetic_frame(hashlib.sha256(b"RAW2").hexdigest()),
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
    params = {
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
    recipe = create_recipe(
        manifest_bytes,
        params,
        {
            "neutral": None,
            "tone_nodes": None,
            "exposure_gain": None,
            "wb_evidence": None,
            "tone_evidence": None,
        },
    )
    write_recipe(recipe_path, recipe)

    token = CancellationToken()
    orig_bilinear = demosaic_ops.demosaic_bilinear

    def cancel_on_first_demosaic(
        cfa: np.ndarray,
        pattern: tuple[tuple[str, str], tuple[str, str]],
        *,
        dtype: str = "float64",
    ) -> np.ndarray:
        token.cancel()
        return orig_bilinear(cfa, pattern, dtype=dtype)

    monkeypatch.setattr(demosaic_ops, "demosaic_bilinear", cancel_on_first_demosaic)

    out_dir = tmp_path / "out"
    spec = BatchJobSpec(
        recipe_path=recipe_path,
        input=BatchInputSpec(directory=in_dir),
        output=BatchOutputSpec(directory=out_dir, format="tiff", color_space="xyz_d50"),
        policy=BatchPolicySpec(accept_capture_deviations=True, on_mismatch="abort"),
    )

    manifest = run_batch(spec, cancel_token=token)
    assert manifest.status == "cancelled"
    assert manifest.counts["failed"] == 0
    assert manifest.counts["succeeded"] == 0
    assert len(manifest.entries) == 1
    assert manifest.entries[0].status == "cancelled"
    assert not (out_dir / "shot_01.tif").exists()
    assert not (out_dir / "shot_01.json").exists()


def test_execute_step_tail_plans_once_and_checks_cancellation(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from scientific_raw.color.transforms import XyzToWorkingRgbOperator
    from scientific_raw.core.domains import Domain, Layout, WhiteBalanceState
    from scientific_raw.core.metadata import ProcessingContext, SignalDescriptor
    from scientific_raw.export.jpeg import ExportJpegOperator
    from scientific_raw.provenance.executor import RecipeExecutor
    from scientific_raw.provenance.recipe import RecipeStep
    from scientific_raw.workflows.pipeline import _execute_step_tail, build_default_registry

    buf = ImageBuffer(
        data=np.full((8, 8, 3), 0.25, dtype=np.float64),
        descriptor=SignalDescriptor(
            domain=Domain.XYZ_D50,
            layout=Layout.XYZ,
            channels=("X", "Y", "Z"),
            unit="dimensionless",
            encoding="linear",
            white_balance_state=WhiteBalanceState.D50_ADAPTED,
            coordinate_system=CoordinateSystem.RECONSTRUCTED,
            dtype="float64",
        ),
    )
    registry = build_default_registry()
    executor = RecipeExecutor(registry)
    out_jpg = tmp_path / "proxy.jpg"
    steps = [
        RecipeStep(
            id="proxy_srgb",
            operator="color.xyz_to_working_rgb",
            params={
                "color_space": "srgb",
                "apply_srgb_trc": True,
                "apply_trc": True,
                "target_dtype": "float64",
            },
        ),
        RecipeStep(
            id="proxy_export",
            operator="export.jpeg",
            params={"output_path": str(out_jpg), "quality": 85},
        ),
    ]

    plan_calls = {"rgb": 0, "jpeg": 0}
    orig_rgb_plan = XyzToWorkingRgbOperator.plan
    orig_jpeg_plan = ExportJpegOperator.plan

    def spy_rgb_plan(self, buffer, params, context):
        plan_calls["rgb"] += 1
        return orig_rgb_plan(self, buffer, params, context)

    def spy_jpeg_plan(self, buffer, params, context):
        plan_calls["jpeg"] += 1
        return orig_jpeg_plan(self, buffer, params, context)

    monkeypatch.setattr(XyzToWorkingRgbOperator, "plan", spy_rgb_plan)
    monkeypatch.setattr(ExportJpegOperator, "plan", spy_jpeg_plan)

    token = CancellationToken()
    ctx = ProcessingContext(mode="standard", metadata={"cancellation_token": token})
    _, records, _ = _execute_step_tail(executor, registry, buf, steps, ctx)
    assert plan_calls == {"rgb": 1, "jpeg": 1}
    assert records[0].resolved_params["color_space"] == "srgb"
    assert records[1].resolved_params["quality"] == 85
    assert out_jpg.is_file()

    # Cancelling during the first tail step prevents executing the second step.
    out_jpg2 = tmp_path / "proxy_cancelled.jpg"
    steps2 = [
        steps[0],
        RecipeStep(
            id="proxy_export",
            operator="export.jpeg",
            params={"output_path": str(out_jpg2), "quality": 85},
        ),
    ]
    orig_rgb_exec = XyzToWorkingRgbOperator.execute

    def cancel_inside_rgb(self, buffer, params, context):
        res = orig_rgb_exec(self, buffer, params, context)
        token.cancel()
        return res

    monkeypatch.setattr(XyzToWorkingRgbOperator, "execute", cancel_inside_rgb)
    with pytest.raises(ScientificRawError) as exc_info:
        _execute_step_tail(executor, registry, buf, steps2, ctx)
    assert exc_info.value.code == ErrorCode.CANCELLED
    assert not out_jpg2.exists()
