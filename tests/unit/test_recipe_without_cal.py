"""Recipes made without a CAL: color from a DCP or the camera database (ADR-008)."""

import hashlib
import json
from pathlib import Path

import pytest
from test_batch_cli_and_mcp import _default_recipe_parameters, _setup_synthetic_batch
from test_catalog_color import _dcp, _row

from scientific_raw.batch.runner import audit_batch, run_batch
from scientific_raw.batch.schemas import BatchJobSpec
from scientific_raw.catalog import client
from scientific_raw.core.errors import ScientificRawError
from scientific_raw.mcp.controller import ScientificRawAgentController
from scientific_raw.mcp.exceptions import ScientificRawMcpError
from scientific_raw.provenance.develop_recipe import (
    create_recipe,
    has_cal,
    read_recipe,
    write_recipe,
)
from scientific_raw.workflows.pipeline import develop_raw_service

CAMERA = ("NIKON CORPORATION", "NIKON D90")
NO_ADJUSTMENTS = {
    "neutral": None,
    "tone_nodes": None,
    "exposure_gain": None,
    "wb_evidence": None,
    "tone_evidence": None,
}
SOURCE_SHA = hashlib.sha256(b"RAW2").hexdigest()


def _parameters(source: str, **changes):
    return {**_default_recipe_parameters(), "color_source": source, "wb_mode": "camera", **changes}


def _recipe(path: Path, source: str, *, camera=CAMERA, sha=SOURCE_SHA) -> Path:
    identity = {"sha256": sha, "manufacturer": camera[0], "model": camera[1]}
    snapshot = (
        {
            "camera": {"manufacturer": camera[0], "model": camera[1]},
            "color": {
                "contract": client.CONTRACT,
                "downloaded_at": "2026-12-24",
                "profile": _row(),
            },
        }
        if source == "catalog"
        else None
    )
    write_recipe(
        path,
        create_recipe(
            None,
            _parameters(source),
            NO_ADJUSTMENTS,
            source_capture=identity,
            catalog_snapshot=snapshot,
            dcp_bytes=_dcp() if source == "dcp" else None,
        ),
    )
    return path


@pytest.mark.parametrize("source", ["dcp", "catalog"])
def test_batch_without_cal_needs_confirmation_and_the_same_camera(monkeypatch, tmp_path, source):
    _, in_dir, out_dir = _setup_synthetic_batch(monkeypatch, tmp_path)
    recipe = _recipe(tmp_path / "nocal.recipe", source)
    assert not has_cal(recipe) and read_recipe(recipe)[1] is None
    monkeypatch.setenv(client.CACHE_VARIABLE, str(tmp_path / "empty"))
    monkeypatch.setenv(client.OFFLINE_VARIABLE, "1")

    def spec(path, out, accept=True):
        return BatchJobSpec.model_validate(
            {
                "recipe_path": str(path),
                "input": {"directory": str(in_dir)},
                "output": {"directory": str(out)},
                "policy": {"accept_capture_deviations": accept},
            }
        )

    refused = audit_batch(spec(recipe, out_dir, accept=False))
    assert [i.decision for i in refused.items] == ["requires_authorization", "process"]
    assert refused.manifest_sha256 is None and not refused.can_run

    done = run_batch(spec(recipe, out_dir))
    assert done.counts["succeeded"] == 2 and done.manifest_sha256 is None

    other = _recipe(tmp_path / "other.recipe", source, camera=("NIKON CORPORATION", "NIKON D610"))
    skipped = audit_batch(spec(other, tmp_path / "other"))
    assert {i.decision for i in skipped.items} == {"skip"}
    assert all("CAMERA_MISMATCH" in i.reasons for i in skipped.items)


def test_pipeline_binds_a_recipe_without_cal_to_capture_and_camera(monkeypatch, tmp_path):
    _, in_dir, _ = _setup_synthetic_batch(monkeypatch, tmp_path)
    options = {"wb_mode": "camera", "demosaicing": "bilinear", "scratch_directory": tmp_path}
    recipe = _recipe(tmp_path / "nocal.recipe", "dcp")
    _, report, resolution = develop_raw_service(
        in_dir / "img_02.nef", output_path=tmp_path / "own.tif", manifest_path=recipe, **options
    )
    assert resolution.profile_source == "dcp_only" and report is not None
    with pytest.raises(ScientificRawError, match="requires authorization"):
        develop_raw_service(
            in_dir / "img_01.nef", output_path=tmp_path / "x.tif", manifest_path=recipe, **options
        )
    other = _recipe(tmp_path / "other.recipe", "dcp", camera=("NIKON CORPORATION", "NIKON D610"))
    with pytest.raises(ScientificRawError, match="another camera model"):
        develop_raw_service(
            in_dir / "img_02.nef", output_path=tmp_path / "y.tif", manifest_path=other, **options
        )


def test_save_and_transfer_without_cal_through_mcp(monkeypatch, tmp_path):
    _, in_dir, _ = _setup_synthetic_batch(monkeypatch, tmp_path)
    from scientific_raw.workflows import pipeline

    monkeypatch.setattr(
        "scientific_raw.mcp.controller_inputs.inspect_raw_service", pipeline.inspect_raw_service
    )
    # The preview decodes the file itself; these synthetic captures are not real RAW files.
    monkeypatch.setattr(ScientificRawAgentController, "render_preview", lambda self, *a, **k: {})
    dcp = tmp_path / "profile.dcp"
    dcp.write_bytes(_dcp())
    controller = ScientificRawAgentController()
    controller.load_raw_file(str(in_dir / "img_01.nef"), render_preview=False)
    path = tmp_path / "saved.recipe"
    with pytest.raises(ScientificRawMcpError, match="Without a CAL"):
        controller.save_develop_recipe(str(path))
    controller.load_dcp_profile(str(dcp))
    controller.session.params.wb_mode = "evaluator"  # choosing the DCP has to replace it
    controller.update_parameters(
        color_source="dcp", demosaicing="bilinear", apply_hue_sat_map=False
    )
    assert controller.session.params.wb_mode == "camera"
    controller.save_develop_recipe(str(path))
    saved = read_recipe(path)[0]
    assert (
        saved.manifest is None
        and saved.source_capture["sha256"] == controller.session.inspection.file_sha256
    )

    controller.load_raw_file(str(in_dir / "img_02.nef"), render_preview=False)
    audit = controller.audit_develop_recipe(str(path))["data"]
    assert audit["calibration"]["reason"] == "recipe_without_cal"
    accepted = {
        "accepted_recipe_sha256": audit["recipe_sha256"],
        "accepted_capture_sha256": audit["capture"]["capture_sha256"],
        "accepted_current_manifest_sha256": None,
    }
    with pytest.raises(ScientificRawMcpError):
        controller.load_develop_recipe(str(path), **accepted)
    controller.load_develop_recipe(str(path), accept_deviations=True, **accepted)
    assert controller.session.recipe_authorization.manifest_sha256 is None
    exported = tmp_path / "moved.tif"
    controller.develop_and_export(output_path=str(exported), save_report_json=False)
    assert exported.is_file()
    controller.save_develop_recipe(str(tmp_path / "again.recipe"))
    assert read_recipe(tmp_path / "again.recipe")[0].source_capture == saved.source_capture

    other = tmp_path / "other.recipe"
    write_recipe(
        other,
        create_recipe(
            None,
            saved.parameters,
            NO_ADJUSTMENTS,
            dcp_bytes=_dcp(),
            source_capture={**saved.source_capture, "model": "NIKON D610"},
        ),
    )
    with pytest.raises(ScientificRawMcpError, match="another camera model"):
        controller.audit_develop_recipe(str(other))


@pytest.mark.parametrize(
    "changes",
    [
        {"color_source": "cal"},
        {"color_source": "auto"},
        {"wb_mode": "evaluator"},
        {"mode": "standard", "denoise_source": "MANIFEST"},
    ],
)
def test_recipe_without_cal_refuses_what_only_a_cal_provides(changes):
    identity = {"sha256": SOURCE_SHA, "manufacturer": CAMERA[0], "model": CAMERA[1]}
    with pytest.raises(ValueError):
        create_recipe(
            None,
            {**_parameters("dcp"), **changes},
            NO_ADJUSTMENTS,
            dcp_bytes=_dcp(),
            source_capture=identity,
        )


def test_tampered_camera_is_detected(tmp_path):
    path = _recipe(tmp_path / "x.recipe", "dcp")
    data = json.loads(path.read_text(encoding="utf-8"))
    data["source_capture"]["model"] = "NIKON D610"
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError, match="recipe hash"):
        read_recipe(path)
