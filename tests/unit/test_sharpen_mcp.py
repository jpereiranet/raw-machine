"""Sharpening through the headless agent controller."""

from __future__ import annotations

import base64
import io
from pathlib import Path

import numpy as np
import pytest
import tifffile
from PIL import Image
from test_detail_service import dcp, write_dng  # noqa: F401  (fixture and DNG writer)

from scientific_raw.detail.loupe import to_display
from scientific_raw.mcp.controller import ScientificRawAgentController
from scientific_raw.mcp.exceptions import ScientificRawMcpError
from scientific_raw.mcp.server import build_default_registry
from scientific_raw.provenance.develop_recipe import read_recipe


def _pixels(image: dict) -> np.ndarray:
    return np.asarray(Image.open(io.BytesIO(base64.b64decode(image["base64"]))))


def test_loupe_matches_the_export_and_the_recipe_keeps_the_settings(
    monkeypatch,
    tmp_path: Path,
    dcp: Path,  # noqa: F811 - pytest fixture
) -> None:
    monkeypatch.setattr(ScientificRawAgentController, "render_preview", lambda self, *a, **k: {})
    raw = write_dng(tmp_path / "m.dng", size=(384, 448), blur=0.7, noise=0.002)
    controller = ScientificRawAgentController()
    controller.load_raw_file(str(raw), render_preview=False)
    controller.load_dcp_profile(str(dcp))
    controller.update_parameters(color_source="dcp", apply_hue_sat_map=False)
    with pytest.raises(ScientificRawMcpError, match="Fine Tuning"):
        controller.render_sharpness_loupe()
    controller.update_parameters(
        mode="standard", sharpen_amount=0.8, sharpen_noise_threshold=0.0, denoise_strength=0.0
    )
    with pytest.raises(ScientificRawMcpError):
        controller.update_parameters(sharpen_radius=4.0)
    effects = controller.get_parameters()["data"]["parameter_effects"]["sharpen_amount"]
    assert effects == {"preview": False, "export": True}

    data = controller.render_sharpness_loupe(x=200, y=180, size=128)["data"]
    assert data["status"] == "ready" and data["diagnostics"]["applied"]
    assert data["image_size"] == [448, 384] and data["settings"]["amount"] == 0.8
    plain = controller.render_sharpness_loupe(x=200, y=180, size=128, original=True)["data"]
    assert not np.array_equal(_pixels(data["image"]), _pixels(plain["image"]))

    output = tmp_path / "out.tif"
    controller.develop_and_export(output_path=str(output), save_report_json=False)
    box = data["box"]
    crop = tifffile.imread(output)[
        box["top"] : box["top"] + box["height"], box["left"] : box["left"] + box["width"]
    ]
    np.testing.assert_allclose(
        _pixels(data["image"]).astype(int), to_display(crop).astype(int), atol=1
    )

    recipe = tmp_path / "s.recipe"
    controller.save_develop_recipe(str(recipe))
    stored = read_recipe(recipe)[0]
    assert stored.schema_version == "1.4.0" and stored.parameters["sharpen_amount"] == 0.8
    controller.update_parameters(sharpen_amount=0.0)
    audit = controller.audit_develop_recipe(str(recipe))["data"]
    controller.load_develop_recipe(
        str(recipe),
        accepted_recipe_sha256=audit["recipe_sha256"],
        accept_deviations=True,
        accepted_capture_sha256=audit["capture"]["capture_sha256"],
        accepted_current_manifest_sha256=None,
    )
    assert controller.session.params.sharpen_amount == 0.8


def test_tool_is_registered_with_its_parameters() -> None:
    tools = {
        t["name"]: t for t in build_default_registry(ScientificRawAgentController()).list_tools()
    }
    assert "render_sharpness_loupe" in tools
    assert "sharpen_amount" in str(tools["update_parameters"])
