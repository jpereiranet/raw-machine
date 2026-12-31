"""Master resampling through the real develop flow, not only the operator (synthetic data)."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
import tifffile
from test_detail_service import dcp, write_dng  # noqa: F401  (fixture and DNG writer)

from scientific_raw.batch.runner import run_batch
from scientific_raw.batch.schemas import BatchJobSpec
from scientific_raw.export.resample import downsample_image
from scientific_raw.mcp.controller import ScientificRawAgentController
from scientific_raw.workflows import pipeline
from scientific_raw.workflows.pipeline import develop_raw_service

SIZE = (64, 96)  # as write_dng takes it: height, width
HALF = {"enabled": True, "mode": "factor", "value": 0.5, "method": "area"}


def _develop(raw: Path, profile: Path, out: Path, **options):
    settings = {"color_source": "dcp", "wb_mode": "camera", "apply_hue_sat_map": False} | options
    _, report, _ = develop_raw_service(raw, output_path=out, profile_path=profile, **settings)
    return tifffile.imread(out) if out.suffix in (".tif", ".tiff") else None, report


@pytest.mark.parametrize("demosaicing", ["malvar2004", "superpixel"])
@pytest.mark.parametrize("output_format", ["tiff", "jpeg"])
def test_the_master_is_resampled_after_demosaicing(
    tmp_path: Path,
    dcp: Path,  # noqa: F811 - pytest fixture
    demosaicing: str,
    output_format: str,
) -> None:
    raw = write_dng(tmp_path / "a.dng", size=SIZE)
    out = tmp_path / f"half.{output_format}"
    options = {"output_format": output_format, "color_space": "srgb", "encoding": "uint16"}
    if output_format == "jpeg":
        options["encoding"] = "uint8"
    _, report = _develop(raw, dcp, out, demosaicing=demosaicing, resample_options=HALF, **options)
    full = (32, 48) if demosaicing == "superpixel" else SIZE
    step = next(s for s in report.steps if s.operator_id == "transform.downsample")
    assert step.shape == (full[0] // 2, full[1] // 2, 3)
    assert out.is_file()


def test_resampled_pixels_are_those_of_the_full_size_image_reduced(
    tmp_path: Path,
    dcp: Path,  # noqa: F811 - pytest fixture
) -> None:
    raw = write_dng(tmp_path / "a.dng", size=SIZE)
    full, _ = _develop(raw, dcp, tmp_path / "full.tif", color_space="xyz_d50")
    half, _ = _develop(
        raw, dcp, tmp_path / "half.tif", color_space="xyz_d50", resample_options=HALF
    )
    reduced = downsample_image(full, mode="factor", value=0.5, method="area")[0]
    np.testing.assert_allclose(half, reduced, atol=1e-6)

    # With a crop, the resample works on what is kept.
    cut, _ = _develop(
        raw,
        dcp,
        tmp_path / "cut.tif",
        color_space="xyz_d50",
        crop=(10 / 96, 8 / 64, 40 / 96, 24 / 64),
        resample_options=HALF,
    )
    reduced = downsample_image(full[8:32, 10:50], mode="factor", value=0.5, method="area")[0]
    np.testing.assert_allclose(cut, reduced, atol=1e-6)


def test_master_and_proxy_can_both_be_reduced(
    tmp_path: Path,
    dcp: Path,  # noqa: F811 - pytest fixture
) -> None:
    raw = write_dng(tmp_path / "a.dng", size=SIZE)
    proxy = tmp_path / "proxy.jpg"
    master, _ = _develop(
        raw,
        dcp,
        tmp_path / "master.tif",
        color_space="srgb",
        resample_options=HALF,
        proxy_options={
            "enabled": True,
            "output_path": str(proxy),
            "resolution_mode": "max_edge",
            "max_edge": 24,
        },
    )
    assert master.shape == (32, 48, 3)
    assert proxy.is_file()


def test_large_captures_demosaiced_on_disk_are_resampled_too(
    monkeypatch,
    tmp_path: Path,
    dcp: Path,  # noqa: F811 - pytest fixture
) -> None:
    raw = write_dng(tmp_path / "a.dng", size=SIZE)
    in_memory, _ = _develop(
        raw, dcp, tmp_path / "memory.tif", color_space="srgb", resample_options=HALF
    )
    monkeypatch.setattr(pipeline, "_MALVAR_MEMMAP_PIXEL_THRESHOLD", 0)
    scratch = tmp_path / "scratch"
    on_disk, _ = _develop(
        raw,
        dcp,
        tmp_path / "disk.tif",
        color_space="srgb",
        resample_options=HALF,
        scratch_directory=scratch,
    )
    np.testing.assert_array_equal(on_disk, in_memory)
    assert not list(scratch.glob("*.mmap"))


def test_a_batch_job_resamples_its_master(
    monkeypatch,
    tmp_path: Path,
    dcp: Path,  # noqa: F811 - pytest fixture
) -> None:
    monkeypatch.setattr(ScientificRawAgentController, "render_preview", lambda self, *a, **k: {})
    in_dir = tmp_path / "in"
    in_dir.mkdir()
    raw = write_dng(in_dir / "a.dng", size=SIZE)
    controller = ScientificRawAgentController()
    controller.load_raw_file(str(raw), render_preview=False)
    controller.load_dcp_profile(str(dcp))
    controller.update_parameters(color_source="dcp", apply_hue_sat_map=False, color_space="srgb")
    recipe = tmp_path / "half.recipe"
    controller.save_develop_recipe(str(recipe))

    done = run_batch(
        BatchJobSpec.model_validate(
            {
                "recipe_path": str(recipe),
                "input": {"directory": str(in_dir)},
                "output": {"directory": str(tmp_path / "out")},
                "resample": HALF,
                "policy": {"accept_capture_deviations": True},
            }
        )
    )
    assert done.counts["succeeded"] == 1, [entry.error for entry in done.entries]
    (output,) = (tmp_path / "out").rglob("*.tif")
    assert tifffile.imread(output).shape == (32, 48, 3)
