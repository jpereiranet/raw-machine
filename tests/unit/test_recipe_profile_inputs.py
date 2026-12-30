import json
import runpy
from dataclasses import replace
from pathlib import Path

import pytest

from scientific_raw.calibration.manifest import ManifestProfileAdapter, load_manifest_json
from scientific_raw.core.errors import ScientificRawError
from scientific_raw.provenance.develop_recipe import (
    RecipeCaptureAuthorization,
    create_recipe,
    write_recipe,
)
from scientific_raw.workflows.pipeline import (
    resolve_authorized_recipe_inputs,
    resolve_recipe_profile_inputs,
)


def test_recipe_profile_is_resolved_from_verified_original_bytes(tmp_path):
    fixture = Path(__file__).parents[1] / "fixtures" / "manifests" / "calibration_raw.json"
    raw_bytes = fixture.read_bytes()
    expected_manifest, expected_hash = load_manifest_json(fixture)
    expected_profile = ManifestProfileAdapter.from_manifest(expected_manifest)
    recipe = create_recipe(raw_bytes, {}, {})
    path = tmp_path / "sample.recipe"
    write_recipe(path, recipe)
    manifest, manifest_hash, profile, resolution, recipe_hash = resolve_recipe_profile_inputs(path)
    assert manifest == expected_manifest
    assert manifest_hash == expected_hash == resolution.manifest_sha256
    assert profile == expected_profile
    assert recipe_hash == recipe.payload_sha256

    altered = json.loads(path.read_text(encoding="utf-8"))
    altered["manifest"]["device"]["model"] = "different"
    path.write_text(json.dumps(altered), encoding="utf-8")
    with pytest.raises(ValueError, match="recipe hash"):
        resolve_recipe_profile_inputs(path)


def test_authorized_profile_requires_exact_verified_recipe_and_capture(tmp_path):
    fixture = Path(__file__).parents[1] / "fixtures" / "manifests" / "calibration_raw.json"
    manifest, manifest_hash = load_manifest_json(fixture)
    recipe = create_recipe(fixture.read_bytes(), {}, {})
    path = tmp_path / "sample.recipe"
    write_recipe(path, recipe)
    target = "a" * 64
    approval = RecipeCaptureAuthorization(
        recipe_sha256=recipe.payload_sha256,
        manifest_sha256=manifest_hash,
        source_capture_sha256=manifest["source_capture"]["sha256"],
        target_capture_sha256=target,
        accepted_deviations=True,
    )
    result = resolve_authorized_recipe_inputs(path, target, approval)
    assert result[1] == manifest_hash and result[4] == recipe.payload_sha256
    for changed in (
        approval.model_copy(update={"target_capture_sha256": "b" * 64}),
        approval.model_copy(update={"recipe_sha256": "b" * 64}),
        approval.model_copy(update={"accepted_deviations": False}),
    ):
        with pytest.raises(ScientificRawError):
            resolve_authorized_recipe_inputs(path, target, changed)


def test_authorized_recipe_develops_only_matching_target(tmp_path):
    from scientific_raw.workflows.pipeline import develop_frame_service

    helpers = runpy.run_path(
        str(Path(__file__).parents[1] / "integration" / "test_h07_end_to_end.py")
    )
    original = helpers["_synthetic_d90_raw_frame"]()
    target = "a" * 64
    frame = replace(original, source_sha256=target)
    fixture = Path(__file__).parents[1] / "fixtures" / "manifests" / "calibration_raw.json"
    manifest, manifest_hash = load_manifest_json(fixture)
    recipe = create_recipe(fixture.read_bytes(), {}, {})
    path = tmp_path / "sample.recipe"
    write_recipe(path, recipe)
    approval = RecipeCaptureAuthorization(
        recipe_sha256=recipe.payload_sha256,
        manifest_sha256=manifest_hash,
        source_capture_sha256=manifest["source_capture"]["sha256"],
        target_capture_sha256=target,
        accepted_deviations=True,
    )
    with pytest.raises(ScientificRawError):
        develop_frame_service(
            frame, "GBRG", output_path=tmp_path / "rejected.tif", manifest_path=path
        )
    _, report, _ = develop_frame_service(
        frame,
        "GBRG",
        output_path=tmp_path / "output.tif",
        manifest_path=path,
        recipe_authorization=approval,
    )
    assert report.status == "success"
    assert report.recipe_transfer["target_capture_sha256"] == target
    with pytest.raises(ScientificRawError):
        develop_frame_service(
            replace(frame, source_sha256="b" * 64),
            "GBRG",
            output_path=tmp_path / "changed.tif",
            manifest_path=path,
            recipe_authorization=approval,
        )


def test_authorized_recipe_preserves_original_wb_evidence(tmp_path):
    from scientific_raw.workflows.pipeline import develop_frame_service

    helpers = runpy.run_path(
        str(Path(__file__).parents[1] / "integration" / "test_h07_end_to_end.py")
    )
    frame = replace(helpers["_synthetic_d90_raw_frame"](), source_sha256="a" * 64)
    fixture = Path(__file__).parents[1] / "fixtures" / "manifests" / "calibration_raw.json"
    manifest, manifest_hash = load_manifest_json(fixture)
    source = manifest["source_capture"]["sha256"]
    neutral = (0.4, 0.8, 0.7)
    evidence = {
        "capture_sha256": source,
        "manifest_sha256": manifest_hash,
        "profile_sha256": manifest["profile"]["sha256"],
        "neutral": list(neutral),
    }
    adjustments = {
        "neutral": list(neutral),
        "tone_nodes": None,
        "exposure_gain": None,
        "wb_evidence": evidence,
        "tone_evidence": None,
    }
    recipe = create_recipe(fixture.read_bytes(), {}, adjustments)
    path = tmp_path / "sample.recipe"
    write_recipe(path, recipe)
    approval = RecipeCaptureAuthorization(
        recipe_sha256=recipe.payload_sha256,
        manifest_sha256=manifest_hash,
        source_capture_sha256=source,
        target_capture_sha256=frame.source_sha256,
        accepted_deviations=True,
    )
    _, report, _ = develop_frame_service(
        frame,
        "GBRG",
        output_path=tmp_path / "wb.tif",
        manifest_path=path,
        recipe_authorization=approval,
        mode="standard",
        camera_neutral_override=neutral,
        chart_evidence={"wb": evidence},
    )
    assert report.chart_calibration["wb"]["capture_sha256"] == source
    assert report.recipe_transfer["target_capture_sha256"] == frame.source_sha256


@pytest.mark.parametrize("mode", ["strict", "standard"])
@pytest.mark.parametrize("ev", [-2.0, 0.5, 1.0])
def test_manual_exposure_is_a_linear_gain_in_every_mode(tmp_path, mode, ev):
    import numpy as np

    from scientific_raw.workflows.pipeline import develop_frame_service

    helpers = runpy.run_path(
        str(Path(__file__).parents[1] / "integration" / "test_h07_end_to_end.py")
    )
    frame = helpers["_synthetic_d90_raw_frame"]()
    fixture = Path(__file__).parents[1] / "fixtures" / "manifests" / "calibration_raw.json"
    base, _, _ = develop_frame_service(
        frame, "GBRG", output_path=tmp_path / "base.tif", manifest_path=fixture, mode=mode
    )
    result, report, _ = develop_frame_service(
        frame,
        "GBRG",
        output_path=tmp_path / "gain.tif",
        manifest_path=fixture,
        mode=mode,
        exposure_ev=ev,
    )
    np.testing.assert_allclose(result.data, base.data * 2.0**ev, rtol=1e-12, atol=1e-12)
    assert any(step.operator_id == "tone.exposure_gain" for step in report.steps)


@pytest.mark.parametrize("ev", [-2.0, 1.0])
def test_preview_exposure_is_the_same_linear_gain(tmp_path, monkeypatch, ev):
    from types import SimpleNamespace

    import numpy as np

    from scientific_raw.gui.preview_service import PreviewService

    helpers = runpy.run_path(
        str(Path(__file__).parents[1] / "integration" / "test_h07_end_to_end.py")
    )
    frame = helpers["_synthetic_d90_raw_frame"]()
    fixture = Path(__file__).parents[1] / "fixtures" / "manifests" / "calibration_raw.json"
    pattern = (("G1", "B"), ("R", "G2"))
    monkeypatch.setattr(
        PreviewService,
        "_load_frame",
        lambda self, path: (frame, SimpleNamespace(camera_whitebalance=None), pattern),
    )

    def render(value):
        return (
            PreviewService()
            .render_fast_preview(
                tmp_path / "synthetic.nef",
                manifest_path=fixture,
                exposure_ev=value,
                wb_mode="evaluator",
            )
            .linear_rgb
        )

    np.testing.assert_allclose(render(ev), render(0.0) * 2.0**ev, rtol=1e-5, atol=1e-7)


def test_recipe_written_with_retired_authorization_field_still_validates():
    from dataclasses import asdict

    from scientific_raw.batch.runner import _StrictRecipeParams
    from scientific_raw.gui.state import DevelopParameters

    legacy = {**asdict(DevelopParameters()), "exposure_authorized": False}
    assert "exposure_authorized" not in _StrictRecipeParams.model_validate(legacy).model_dump()


def test_authorized_fast_preview_uses_recipe_wb(tmp_path, monkeypatch):
    from types import SimpleNamespace

    import numpy as np

    from scientific_raw.gui.preview_service import PreviewService

    helpers = runpy.run_path(
        str(Path(__file__).parents[1] / "integration" / "test_h07_end_to_end.py")
    )
    frame = replace(helpers["_synthetic_d90_raw_frame"](), source_sha256="a" * 64)
    fixture = Path(__file__).parents[1] / "fixtures" / "manifests" / "calibration_raw.json"
    manifest, manifest_hash = load_manifest_json(fixture)
    recipe = create_recipe(fixture.read_bytes(), {}, {})
    path = tmp_path / "sample.recipe"
    write_recipe(path, recipe)
    approval = RecipeCaptureAuthorization(
        recipe_sha256=recipe.payload_sha256,
        manifest_sha256=manifest_hash,
        source_capture_sha256=manifest["source_capture"]["sha256"],
        target_capture_sha256=frame.source_sha256,
        accepted_deviations=True,
    )
    pattern = (("G1", "B"), ("R", "G2"))
    monkeypatch.setattr(
        PreviewService,
        "_load_frame",
        lambda self, path: (frame, SimpleNamespace(camera_whitebalance=None), pattern),
    )
    service = PreviewService()
    baseline = service.render_fast_preview(
        tmp_path / "synthetic.nef",
        manifest_path=path,
        recipe_authorization=approval,
        wb_mode="evaluator",
    )
    adjusted = service.render_fast_preview(
        tmp_path / "synthetic.nef",
        manifest_path=path,
        recipe_authorization=approval,
        wb_mode="evaluator",
        camera_neutral_override=(0.8, 0.8, 0.7),
    )
    assert adjusted.wb_applied
    assert not np.allclose(baseline.linear_rgb, adjusted.linear_rgb)


def test_authorized_hfp_uses_recipe_on_target_capture(tmp_path, monkeypatch):
    import hashlib

    import scientific_raw.gui.hfp_service as hfp
    import scientific_raw.scratch as scratch
    from scientific_raw.mcp.controller import ScientificRawAgentController
    from scientific_raw.workflows.pipeline import develop_frame_service

    helpers = runpy.run_path(
        str(Path(__file__).parents[1] / "integration" / "test_h07_end_to_end.py")
    )
    raw = tmp_path / "target.nef"
    raw.write_bytes(b"synthetic metadata-only capture")
    target = hashlib.sha256(raw.read_bytes()).hexdigest()
    frame = replace(helpers["_synthetic_d90_raw_frame"](), source_sha256=target)
    fixture = Path(__file__).parents[1] / "fixtures" / "manifests" / "calibration_raw.json"
    manifest, manifest_hash = load_manifest_json(fixture)
    recipe = create_recipe(fixture.read_bytes(), {}, {})
    path = tmp_path / "sample.recipe"
    write_recipe(path, recipe)
    approval = RecipeCaptureAuthorization(
        recipe_sha256=recipe.payload_sha256,
        manifest_sha256=manifest_hash,
        source_capture_sha256=manifest["source_capture"]["sha256"],
        target_capture_sha256=target,
        accepted_deviations=True,
    )
    controller = ScientificRawAgentController()
    controller.session.raw_path = raw
    controller.session.manifest_path = path
    controller.session.recipe_authorization = approval
    controller.session.params.color_space = "srgb"
    monkeypatch.setattr(scratch, "configured_directory", lambda: tmp_path)
    monkeypatch.setattr(
        hfp,
        "develop_raw_service",
        lambda _path, **kwargs: develop_frame_service(frame, "GBRG", **kwargs),
    )
    result = hfp.render_hfp(hfp.capture_hfp_request(controller.session), controller.session.scratch)
    assert result.image.shape == (16, 16, 3)
    del result
    controller.session.scratch.close()


def test_retired_noise_switch_keeps_what_old_recipes_asked_for():
    from dataclasses import asdict

    from scientific_raw.batch.runner import _StrictRecipeParams
    from scientific_raw.gui.state import DevelopParameters

    base = asdict(DevelopParameters())
    off = _StrictRecipeParams.model_validate({**base, "denoise_enabled": False}).model_dump()
    on = _StrictRecipeParams.model_validate({**base, "denoise_enabled": True}).model_dump()
    assert off["denoise_strength"] == 0.0 and "denoise_enabled" not in off
    assert on["denoise_strength"] == base["denoise_strength"]


def test_single_develop_and_validate_read_recipe_only_once(tmp_path, monkeypatch):
    from scientific_raw.core.metadata import CaptureMetadata
    from scientific_raw.provenance import develop_recipe as dr_mod
    from scientific_raw.workflows.pipeline import (
        develop_frame_service,
        validate_calibration_service,
    )

    helpers = runpy.run_path(
        str(Path(__file__).parents[1] / "integration" / "test_h07_end_to_end.py")
    )
    frame = replace(helpers["_synthetic_d90_raw_frame"](), source_sha256="a" * 64)
    fixture = Path(__file__).parents[1] / "fixtures" / "manifests" / "calibration_raw.json"
    manifest, manifest_hash = load_manifest_json(fixture)
    recipe = create_recipe(fixture.read_bytes(), {}, {})
    recipe_path = tmp_path / "sample.recipe"
    write_recipe(recipe_path, recipe)
    approval = RecipeCaptureAuthorization(
        recipe_sha256=recipe.payload_sha256,
        manifest_sha256=manifest_hash,
        source_capture_sha256=manifest["source_capture"]["sha256"],
        target_capture_sha256=frame.source_sha256,
        accepted_deviations=True,
    )

    read_count = 0
    orig_read_recipe = dr_mod.read_recipe

    def spy_read_recipe(path: Path):
        nonlocal read_count
        read_count += 1
        return orig_read_recipe(path)

    monkeypatch.setattr(dr_mod, "read_recipe", spy_read_recipe)

    _, report, _ = develop_frame_service(
        frame,
        "GBRG",
        output_path=tmp_path / "out.tif",
        manifest_path=recipe_path,
        recipe_authorization=approval,
        mode="standard",
        apply_baseline_exposure=True,
        camera_baseline=(0.25, "synthetic"),
        keep_output_buffer=False,
    )
    assert report.status == "success"
    assert read_count == 1

    read_count = 0
    monkeypatch.setattr(
        "scientific_raw.workflows.pipeline.inspect_raw_service",
        lambda _p: type(
            "Insp",
            (),
            {
                "camera_make": frame.sensor.camera_make,
                "camera_model": frame.sensor.camera_model,
                "cfa_pattern_string": frame.sensor.cfa_pattern,
                "black_level_per_plane": frame.sensor.black_level_per_plane,
                "white_level_per_plane": frame.sensor.white_level_per_plane,
                "file_sha256": frame.source_sha256,
                "capture": CaptureMetadata(),
                "capture_metadata_sources": {},
            },
        )(),
    )
    resolution = validate_calibration_service(
        manifest_path=recipe_path,
        raw_path=tmp_path / "dummy.nef",
        mode="standard",
        recipe_authorization=approval,
    )
    assert resolution.manifest_sha256 == manifest_hash
    assert read_count == 1


def test_batch_run_reads_recipe_once_and_pins_hash_against_midrun_disk_mutation(
    monkeypatch, tmp_path
):
    from tests.unit.test_batch_cli_and_mcp import _setup_synthetic_batch

    from scientific_raw.batch import BatchJobSpec, run_batch
    from scientific_raw.batch import runner as runner_mod
    from scientific_raw.provenance import develop_recipe as dr_mod

    recipe_path, in_dir, out_dir = _setup_synthetic_batch(monkeypatch, tmp_path)

    read_count = 0
    orig_read_recipe = dr_mod.read_recipe

    def spy_read_recipe(path: Path):
        nonlocal read_count
        read_count += 1
        return orig_read_recipe(path)

    monkeypatch.setattr(dr_mod, "read_recipe", spy_read_recipe)
    monkeypatch.setattr(runner_mod, "read_recipe", spy_read_recipe)

    # Corrupt/overwrite .recipe on disk as soon as the first file runs in develop_raw_service
    orig_dev_raw = runner_mod.develop_raw_service
    mutated = False

    def spy_dev_raw(*args, **kwargs):
        nonlocal mutated
        res = orig_dev_raw(*args, **kwargs)
        if not mutated:
            mutated = True
            recipe_path.write_text('{"corrupted": true}', encoding="utf-8")
        return res

    monkeypatch.setattr(runner_mod, "develop_raw_service", spy_dev_raw)

    spec = BatchJobSpec.model_validate(
        {
            "recipe_path": recipe_path,
            "input": {"directory": in_dir},
            "output": {"directory": out_dir, "format": "tiff", "color_space": "xyz_d50"},
            "policy": {"accept_capture_deviations": True, "on_mismatch": "authorize_same_camera"},
        }
    )
    manifest = run_batch(spec)
    assert manifest.status == "completed"
    assert manifest.counts["succeeded"] == 2
    assert read_count == 1
    for entry in manifest.entries:
        assert entry.status == "succeeded"
        report_data = json.loads((out_dir / entry.report_relative_path).read_text(encoding="utf-8"))
        assert report_data["manifest_sha256"] == manifest.manifest_sha256
        assert report_data["profile_sha256"] == manifest.profile_sha256
