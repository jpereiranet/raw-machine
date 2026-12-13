import json
import runpy
from dataclasses import replace
from pathlib import Path

import pytest

from scientific_raw.calibration.manifest import ManifestProfileAdapter, load_manifest_json
from scientific_raw.provenance.develop_recipe import create_recipe, write_recipe
from scientific_raw.provenance.develop_recipe import RecipeCaptureAuthorization
from scientific_raw.core.errors import ScientificRawError
from scientific_raw.workflows.pipeline import resolve_authorized_recipe_inputs, resolve_recipe_profile_inputs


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
    with pytest.raises(ValueError, match="Hash de receta"):
        resolve_recipe_profile_inputs(path)


def test_authorized_profile_requires_exact_verified_recipe_and_capture(tmp_path):
    fixture = Path(__file__).parents[1] / "fixtures" / "manifests" / "calibration_raw.json"
    manifest, manifest_hash = load_manifest_json(fixture)
    recipe = create_recipe(fixture.read_bytes(), {}, {})
    path = tmp_path / "sample.recipe"
    write_recipe(path, recipe)
    target = "a" * 64
    approval = RecipeCaptureAuthorization(recipe_sha256=recipe.payload_sha256,
        manifest_sha256=manifest_hash, source_capture_sha256=manifest["source_capture"]["sha256"],
        target_capture_sha256=target, accepted_deviations=True)
    result = resolve_authorized_recipe_inputs(path, target, approval)
    assert result[1] == manifest_hash and result[4] == recipe.payload_sha256
    for changed in (approval.model_copy(update={"target_capture_sha256": "b" * 64}),
                    approval.model_copy(update={"recipe_sha256": "b" * 64}),
                    approval.model_copy(update={"accepted_deviations": False})):
        with pytest.raises(ScientificRawError):
            resolve_authorized_recipe_inputs(path, target, changed)


def test_authorized_recipe_develops_only_matching_target(tmp_path):
    from scientific_raw.workflows.pipeline import develop_frame_service

    helpers = runpy.run_path(str(Path(__file__).parents[1] / "integration" / "test_h07_end_to_end.py"))
    original = helpers["_synthetic_d90_raw_frame"]()
    target = "a" * 64
    frame = replace(original, source_sha256=target)
    fixture = Path(__file__).parents[1] / "fixtures" / "manifests" / "calibration_raw.json"
    manifest, manifest_hash = load_manifest_json(fixture)
    recipe = create_recipe(fixture.read_bytes(), {}, {})
    path = tmp_path / "sample.recipe"
    write_recipe(path, recipe)
    approval = RecipeCaptureAuthorization(recipe_sha256=recipe.payload_sha256,
        manifest_sha256=manifest_hash, source_capture_sha256=manifest["source_capture"]["sha256"],
        target_capture_sha256=target, accepted_deviations=True)
    with pytest.raises(ScientificRawError):
        develop_frame_service(frame, "GBRG", output_path=tmp_path / "rejected.tif", manifest_path=path)
    _, report, _ = develop_frame_service(frame, "GBRG", output_path=tmp_path / "output.tif",
                                          manifest_path=path, recipe_authorization=approval)
    assert report.status == "success"
    assert report.recipe_transfer["target_capture_sha256"] == target
    with pytest.raises(ScientificRawError):
        develop_frame_service(replace(frame, source_sha256="b" * 64), "GBRG",
            output_path=tmp_path / "changed.tif", manifest_path=path, recipe_authorization=approval)


def test_authorized_recipe_preserves_original_wb_evidence(tmp_path):
    from scientific_raw.workflows.pipeline import develop_frame_service

    helpers = runpy.run_path(str(Path(__file__).parents[1] / "integration" / "test_h07_end_to_end.py"))
    frame = replace(helpers["_synthetic_d90_raw_frame"](), source_sha256="a" * 64)
    fixture = Path(__file__).parents[1] / "fixtures" / "manifests" / "calibration_raw.json"
    manifest, manifest_hash = load_manifest_json(fixture)
    source = manifest["source_capture"]["sha256"]
    neutral = (0.4, 0.8, 0.7)
    evidence = {"capture_sha256": source, "manifest_sha256": manifest_hash,
                "profile_sha256": manifest["profile"]["sha256"], "neutral": list(neutral)}
    adjustments = {"neutral": list(neutral), "tone_nodes": None, "exposure_gain": None,
                   "wb_evidence": evidence, "tone_evidence": None}
    recipe = create_recipe(fixture.read_bytes(), {}, adjustments)
    path = tmp_path / "sample.recipe"
    write_recipe(path, recipe)
    approval = RecipeCaptureAuthorization(recipe_sha256=recipe.payload_sha256,
        manifest_sha256=manifest_hash, source_capture_sha256=source,
        target_capture_sha256=frame.source_sha256, accepted_deviations=True)
    _, report, _ = develop_frame_service(frame, "GBRG", output_path=tmp_path / "wb.tif",
        manifest_path=path, recipe_authorization=approval, mode="standard",
        camera_neutral_override=neutral, chart_evidence={"wb": evidence})
    assert report.chart_calibration["wb"]["capture_sha256"] == source
    assert report.recipe_transfer["target_capture_sha256"] == frame.source_sha256


def test_authorized_manual_exposure_is_applied_in_develop(tmp_path):
    import numpy as np
    from scientific_raw.workflows.pipeline import develop_frame_service

    helpers = runpy.run_path(str(Path(__file__).parents[1] / "integration" / "test_h07_end_to_end.py"))
    frame = helpers["_synthetic_d90_raw_frame"]()
    fixture = Path(__file__).parents[1] / "fixtures" / "manifests" / "calibration_raw.json"
    base, _, _ = develop_frame_service(frame, "GBRG", output_path=tmp_path / "base.tif",
                                       manifest_path=fixture, mode="standard")
    result, report, _ = develop_frame_service(frame, "GBRG", output_path=tmp_path / "gain.tif",
        manifest_path=fixture, mode="standard", exposure_ev=1.0, exposure_authorized=True)
    np.testing.assert_allclose(result.data, base.data * 2, rtol=1e-12, atol=1e-12)
    assert any(step.operator_id == "tone.exposure_gain" for step in report.steps)
    with pytest.raises(ScientificRawError):
        develop_frame_service(frame, "GBRG", output_path=tmp_path / "no.tif",
                              manifest_path=fixture, mode="standard", exposure_ev=1.0)


def test_authorized_fast_preview_uses_recipe_wb(tmp_path, monkeypatch):
    import numpy as np
    from types import SimpleNamespace
    from scientific_raw.gui.preview_service import PreviewService

    helpers = runpy.run_path(str(Path(__file__).parents[1] / "integration" / "test_h07_end_to_end.py"))
    frame = replace(helpers["_synthetic_d90_raw_frame"](), source_sha256="a" * 64)
    fixture = Path(__file__).parents[1] / "fixtures" / "manifests" / "calibration_raw.json"
    manifest, manifest_hash = load_manifest_json(fixture)
    recipe = create_recipe(fixture.read_bytes(), {}, {})
    path = tmp_path / "sample.recipe"
    write_recipe(path, recipe)
    approval = RecipeCaptureAuthorization(recipe_sha256=recipe.payload_sha256,
        manifest_sha256=manifest_hash, source_capture_sha256=manifest["source_capture"]["sha256"],
        target_capture_sha256=frame.source_sha256, accepted_deviations=True)
    pattern = (("G1", "B"), ("R", "G2"))
    monkeypatch.setattr(PreviewService, "_load_frame",
                        lambda self, path: (frame, SimpleNamespace(camera_whitebalance=None), pattern))
    service = PreviewService()
    baseline = service.render_fast_preview(tmp_path / "synthetic.nef", manifest_path=path,
        recipe_authorization=approval, wb_mode="evaluator")
    adjusted = service.render_fast_preview(tmp_path / "synthetic.nef", manifest_path=path,
        recipe_authorization=approval, wb_mode="evaluator", camera_neutral_override=(0.8, 0.8, 0.7))
    assert adjusted.wb_applied
    assert not np.allclose(baseline.linear_rgb, adjusted.linear_rgb)


def test_authorized_hfp_uses_recipe_on_target_capture(tmp_path, monkeypatch):
    import hashlib
    import scientific_raw.gui.hfp_service as hfp
    import scientific_raw.scratch as scratch
    from scientific_raw.mcp.controller import ScientificRawAgentController
    from scientific_raw.workflows.pipeline import develop_frame_service

    helpers = runpy.run_path(str(Path(__file__).parents[1] / "integration" / "test_h07_end_to_end.py"))
    raw = tmp_path / "target.nef"
    raw.write_bytes(b"synthetic metadata-only capture")
    target = hashlib.sha256(raw.read_bytes()).hexdigest()
    frame = replace(helpers["_synthetic_d90_raw_frame"](), source_sha256=target)
    fixture = Path(__file__).parents[1] / "fixtures" / "manifests" / "calibration_raw.json"
    manifest, manifest_hash = load_manifest_json(fixture)
    recipe = create_recipe(fixture.read_bytes(), {}, {})
    path = tmp_path / "sample.recipe"
    write_recipe(path, recipe)
    approval = RecipeCaptureAuthorization(recipe_sha256=recipe.payload_sha256,
        manifest_sha256=manifest_hash, source_capture_sha256=manifest["source_capture"]["sha256"],
        target_capture_sha256=target, accepted_deviations=True)
    controller = ScientificRawAgentController()
    controller.session.raw_path = raw
    controller.session.manifest_path = path
    controller.session.recipe_authorization = approval
    controller.session.params.color_space = "srgb"
    monkeypatch.setattr(scratch, "configured_directory", lambda: tmp_path)
    monkeypatch.setattr(hfp, "develop_raw_service",
                        lambda _path, **kwargs: develop_frame_service(frame, "GBRG", **kwargs))
    result = hfp.render_hfp(hfp.capture_hfp_request(controller.session), controller.session.scratch)
    assert result.image.shape == (16, 16, 3)
    del result
    controller.session.scratch.close()
