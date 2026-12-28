"""Unit tests for CFA pattern classification, layout detection, and RawPyDecoder."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from scientific_raw.core import ErrorCode, Layout, ScientificRawError
from scientific_raw.decoders import (
    RawPyDecoder,
    bayer_plane_masks,
    cfa_pattern_to_string,
    classify_bayer_pattern,
    detect_layout,
)


def test_classify_bayer_pattern_respects_custom_color_desc() -> None:
    # Non-RGBG color_desc order (e.g., B G R G)
    raw_pattern = np.array([[1, 0], [2, 3]], dtype=np.uint8)
    vis = classify_bayer_pattern(raw_pattern, b"BGRG")
    assert vis == (("G1", "B"), ("R", "G2"))
    assert cfa_pattern_to_string(vis) == "GBRG"


def test_detect_layout_never_mislabels_xtrans_mono_or_rgb() -> None:
    assert (
        detect_layout(
            num_colors=3,
            color_desc=b"RGBG",
            raw_pattern=np.zeros((6, 6), dtype=np.uint8),
        )
        == Layout.XTRANS
    )
    assert (
        detect_layout(num_colors=1, color_desc=b"G", raw_pattern=None)
        == Layout.MONOCHROME
    )
    assert (
        detect_layout(
            num_colors=3,
            color_desc=b"RGB",
            raw_pattern=None,
            is_three_channel_rgb=True,
        )
        == Layout.LINEAR_RGB
    )


def test_bayer_plane_masks_odd_shape_and_phase_offset() -> None:
    vis = (("G1", "B"), ("R", "G2"))
    masks = bayer_plane_masks((5, 7), vis, phase_offset=(1, 1))
    total = sum(np.count_nonzero(m) for m in masks.values())
    assert total == 35
    # With phase_offset=(1, 1), pixel (0, 0) lands on pattern (1, 1) -> G2
    assert masks["G2"][0, 0]
    assert masks["R"][0, 1]


def test_rawpy_decoder_missing_file_raises_unsupported_input(tmp_path: Path) -> None:
    decoder = RawPyDecoder()
    with pytest.raises(ScientificRawError) as exc_info:
        decoder.inspect(tmp_path / "missing.NEF")
    assert exc_info.value.code == ErrorCode.UNSUPPORTED_INPUT


@pytest.mark.parametrize(
    ("left_margin", "top_margin", "expected_str", "expected_black"),
    [
        (0, 0, "RGGB", {"R": 100.0, "G1": 101.0, "G2": 103.0, "B": 102.0}),
        (1, 0, "GRBG", {"R": 100.0, "G1": 101.0, "G2": 103.0, "B": 102.0}),
        (0, 1, "GBRG", {"R": 100.0, "G1": 103.0, "G2": 101.0, "B": 102.0}),
        (1, 3, "BGGR", {"R": 100.0, "G1": 103.0, "G2": 101.0, "B": 102.0}),
    ],
)
def test_rawpy_decoder_odd_margins_shift_visible_pattern_and_levels(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    left_margin: int,
    top_margin: int,
    expected_str: str,
    expected_black: dict[str, float],
) -> None:
    from types import SimpleNamespace

    from scientific_raw.core.metadata import CaptureMetadata
    from scientific_raw.radiometry import normalize_cfa_dng_per_plane
    from scientific_raw.reconstruction.demosaicing import demosaic_malvar2004

    # Full-frame RGGB layout at (0, 0) using rawpy index mapping RGBG:
    # 0->R (black=100), 1->G (black=101), 2->B (black=102), 3->G (black=103).
    raw_pattern = np.array([[0, 1], [3, 2]], dtype=np.uint8)
    full_h, full_w = 16, 16
    vis_h, vis_w = 8, 8
    full_colors = np.tile(raw_pattern, (full_h // 2, full_w // 2))
    # Give each physical color a distinct normalized signal above its plane's black level:
    # R=0.8, G=0.4, B=0.2 (white=4095 for all planes).
    black_by_idx = [100.0, 101.0, 102.0, 103.0]
    target_by_idx = [0.8, 0.4, 0.2, 0.4]
    full_raw = np.empty((full_h, full_w), dtype=np.uint16)
    for idx in range(4):
        dn = int(round(black_by_idx[idx] + target_by_idx[idx] * (4095.0 - black_by_idx[idx])))
        full_raw[full_colors == idx] = dn

    visible_raw = full_raw[top_margin : top_margin + vis_h, left_margin : left_margin + vis_w]

    class FakeRaw:
        color_desc = b"RGBG"
        num_colors = 3
        raw_type = "Flat"
        black_level_per_channel = [100, 101, 102, 103]
        camera_white_level_per_channel = [4095, 4095, 4095, 4095]
        white_level = 4095
        camera_whitebalance = (1.0, 1.0, 1.0, 1.0)
        daylight_whitebalance = (1.0, 1.0, 1.0, 1.0)
        other = SimpleNamespace(timestamp=None)
        metadata = None

        def __init__(self) -> None:
            self.raw_pattern = raw_pattern
            self.raw_image_visible = visible_raw
            self.sizes = SimpleNamespace(
                width=vis_w,
                height=vis_h,
                left_margin=left_margin,
                top_margin=top_margin,
                raw_width=full_w,
                raw_height=full_h,
                flip=0,
            )

        def __enter__(self) -> FakeRaw:
            return self

        def __exit__(self, *_args: object) -> None:
            pass

    raw_file = tmp_path / "odd_margin.nef"
    raw_file.write_bytes(b"SYNTH_RAW")
    fake_rawpy = SimpleNamespace(__version__="0.28.0", libraw_version=(0, 21, 0))
    decoder = RawPyDecoder()
    monkeypatch.setattr(decoder, "_open_rawpy", lambda _p: (fake_rawpy, FakeRaw()))
    monkeypatch.setattr(
        "scientific_raw.decoders.capture_metadata.read_capture_metadata",
        lambda _p, _r: (CaptureMetadata(), {}, {"camera_make": "M", "camera_model": "C"}),
    )

    report = decoder.inspect(raw_file)
    assert report.cfa_pattern_string == expected_str
    assert report.geometry.visible_origin == (left_margin, top_margin)
    assert report.geometry.cfa_phase_offset_raw_full == (left_margin % 2, top_margin % 2)
    assert report.black_level_per_plane == expected_black

    frame = decoder.decode(raw_file, report=report)
    assert frame.sensor.cfa_pattern == expected_str
    assert report.cfa_pattern_visible is not None
    norm, _, _ = normalize_cfa_dng_per_plane(
        frame.buffer.data,
        report.cfa_pattern_visible,
        frame.sensor.black_level_per_plane or {},
        frame.sensor.white_level_per_plane or {},
    )
    rgb = demosaic_malvar2004(norm, report.cfa_pattern_visible)
    # Center pixel must recover R~0.8, G~0.4, B~0.2 regardless of margin parity.
    np.testing.assert_allclose(rgb[vis_h // 2, vis_w // 2], [0.8, 0.4, 0.2], atol=5e-4)


@pytest.mark.parametrize(
    ("raw_type", "num_colors", "raw_pattern", "expected_layout"),
    [
        ("Flat", 3, np.array([[0, 1], [3, 2]], dtype=np.uint8), Layout.BAYER),
        ("Stack", 3, None, Layout.LINEAR_RGB),
        ("Flat", 1, None, Layout.MONOCHROME),
    ],
)
def test_rawpy_decoder_inspect_never_materializes_raw_image_visible(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    raw_type: str,
    num_colors: int,
    raw_pattern: np.ndarray | None,
    expected_layout: Layout,
) -> None:
    from types import SimpleNamespace

    from scientific_raw.core.metadata import CaptureMetadata

    class HeaderOnlyRaw:
        color_desc = b"RGBG" if expected_layout == Layout.BAYER else b"RGB"
        raw_type_attr = raw_type
        black_level_per_channel = [0, 0, 0, 0]
        camera_white_level_per_channel = [4095, 4095, 4095, 4095]
        white_level = 4095
        camera_whitebalance = (1.0, 1.0, 1.0, 1.0)
        daylight_whitebalance = (1.0, 1.0, 1.0, 1.0)
        other = SimpleNamespace(timestamp=None)
        metadata = None

        def __init__(self) -> None:
            self.raw_type = self.raw_type_attr
            self.num_colors = num_colors
            self.raw_pattern = raw_pattern
            self.sizes = SimpleNamespace(
                width=16,
                height=16,
                left_margin=0,
                top_margin=0,
                raw_width=16,
                raw_height=16,
                flip=0,
            )

        @property
        def raw_image_visible(self) -> np.ndarray:
            raise AssertionError("inspect() must not materialize raw_image_visible pixels")

        def __enter__(self) -> HeaderOnlyRaw:
            return self

        def __exit__(self, *_args: object) -> None:
            pass

    raw_file = tmp_path / "header_only.nef"
    raw_file.write_bytes(b"HEADER_ONLY")
    fake_rawpy = SimpleNamespace(__version__="0.28.0", libraw_version=(0, 21, 0))
    decoder = RawPyDecoder()
    monkeypatch.setattr(decoder, "_open_rawpy", lambda _p: (fake_rawpy, HeaderOnlyRaw()))
    monkeypatch.setattr(
        "scientific_raw.decoders.capture_metadata.read_capture_metadata",
        lambda _p, _r: (CaptureMetadata(), {}, {"camera_make": "M", "camera_model": "C"}),
    )

    report = decoder.inspect(raw_file)
    assert report.layout == expected_layout


def test_audit_then_run_batch_hashes_and_inspects_each_raw_once(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    import hashlib

    from scientific_raw.batch import BatchJobSpec, audit_batch, run_batch
    from scientific_raw.core.domains import CoordinateSystem, WhiteBalanceState
    from scientific_raw.core.metadata import CaptureMetadata, Geometry, SignalDescriptor
    from scientific_raw.decoders import rawpy_adapter as adapter_mod
    from scientific_raw.decoders.rawpy_adapter import RawInspectionReport
    from scientific_raw.provenance.develop_recipe import create_recipe, write_recipe

    fixture = Path(__file__).parents[1] / "fixtures" / "manifests" / "calibration_raw.json"
    manifest_bytes = fixture.read_bytes()
    in_dir = tmp_path / "raws"
    in_dir.mkdir()
    raw1 = in_dir / "01.nef"
    raw2 = in_dir / "02.nef"
    raw1.write_bytes(b"SYNTH_RAW_ONE")
    raw2.write_bytes(b"SYNTH_RAW_TWO")

    recipe_path = tmp_path / "job.recipe"
    from tests.unit.test_batch_cli_and_mcp import _default_recipe_parameters

    write_recipe(
        recipe_path,
        create_recipe(
            manifest_bytes,
            _default_recipe_parameters(),
            {
                "neutral": None,
                "tone_nodes": None,
                "exposure_gain": None,
                "wb_evidence": None,
                "tone_evidence": None,
            },
        ),
    )

    inspect_calls: dict[str, int] = {raw1.name: 0, raw2.name: 0}
    decode_verify_flags: list[bool] = []

    def counting_inspect(path: Path) -> RawInspectionReport:
        inspect_calls[path.name] += 1
        data = path.read_bytes()
        sha = hashlib.sha256(data).hexdigest()
        return RawInspectionReport(
            file_name=path.name,
            file_sha256=sha,
            capture=CaptureMetadata(iso=200.0, exposure_time_s=0.01, aperture_f_number=5.6),
            capture_metadata_sources={"iso": "rawpy_libraw"},
            camera_make="NIKON CORPORATION",
            camera_model="NIKON D90",
            rawpy_version="0.28.0",
            libraw_version="0.21.0",
            raw_type="bayer",
            layout=Layout.BAYER,
            color_desc="RGBG",
            num_colors=3,
            cfa_pattern_visible=(("R", "G1"), ("G2", "B")),
            cfa_pattern_string="RGGB",
            geometry=Geometry(visible_size=(16, 16)),
            black_level_per_plane=dict.fromkeys(("R", "G1", "G2", "B"), 100.0),
            white_level_per_plane=dict.fromkeys(("R", "G1", "G2", "B"), 4095.0),
            camera_whitebalance=(2.0, 1.0, 1.5, 1.0),
        )

    class CountingDecoder:
        def decode(
            self, path: Path, *, report: RawInspectionReport | None = None, verify_hash: bool = True
        ):
            from scientific_raw.core.buffers import ImageBuffer, RawFrame
            from scientific_raw.core.metadata import SensorMetadata

            decode_verify_flags.append(verify_hash)
            assert report is not None
            arr = np.full((16, 16), 1000, dtype=np.uint16)
            desc = SignalDescriptor(
                domain=Domain.DECODED_CFA_DN,
                layout=Layout.BAYER,
                channels=("R", "G1", "G2", "B"),
                unit="DN",
                encoding="raw_native",
                white_balance_state=WhiteBalanceState.UNBALANCED,
                coordinate_system=CoordinateSystem.RAW_VISIBLE,
                geometry=Geometry(visible_size=(16, 16)),
                dtype="uint16",
            )
            return RawFrame(
                buffer=ImageBuffer(
                    data=arr,
                    descriptor=desc,
                    applied_operations=("raw.decode@1.0.0",),
                ),
                sensor=SensorMetadata(
                    camera_make="NIKON CORPORATION",
                    camera_model="NIKON D90",
                    cfa_pattern="RGGB",
                    cfa_planes=("R", "G1", "G2", "B"),
                    black_level_per_plane=report.black_level_per_plane,
                    white_level_per_plane=report.white_level_per_plane,
                ),
                capture=report.capture,
                source_sha256=report.file_sha256,
            )

    from scientific_raw.core.domains import Domain

    _ = adapter_mod
    monkeypatch.setattr("scientific_raw.batch.runner.inspect_raw_service", counting_inspect)
    monkeypatch.setattr("scientific_raw.workflows.pipeline.inspect_raw_service", counting_inspect)
    monkeypatch.setattr("scientific_raw.workflows.pipeline.RawPyDecoder", CountingDecoder)

    spec = BatchJobSpec.model_validate(
        {
            "recipe_path": recipe_path,
            "input": {"directory": in_dir},
            "output": {"directory": tmp_path / "out", "format": "tiff", "color_space": "xyz_d50"},
            "policy": {"accept_capture_deviations": True, "on_mismatch": "authorize_same_camera"},
        }
    )
    audit_rep = audit_batch(spec)
    assert inspect_calls == {"01.nef": 1, "02.nef": 1}

    manifest = run_batch(spec, audit_report=audit_rep)
    assert manifest.counts["succeeded"] == 2
    assert inspect_calls == {"01.nef": 1, "02.nef": 1}
    assert decode_verify_flags == [False, False]

    # Mutating a file invalidates cached stat and forces re-inspection on the next run.
    raw2.write_bytes(b"SYNTH_RAW_TWO_MODIFIED")
    spec2 = spec.model_copy(
        update={
            "output": spec.output.model_copy(update={"directory": tmp_path / "out2"}),
        }
    )
    manifest2 = run_batch(spec2, audit_report=audit_rep)
    assert manifest2.counts["succeeded"] == 2
    assert inspect_calls == {"01.nef": 1, "02.nef": 2}
