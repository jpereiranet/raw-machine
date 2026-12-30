"""Sharpening settings from the session to the engine, the recipe and batch."""

from __future__ import annotations

from dataclasses import asdict

import pytest
from test_batch_cli_and_mcp import _setup_synthetic_batch
from test_catalog_color import _dcp
from test_recipe_without_cal import CAMERA, NO_ADJUSTMENTS, SOURCE_SHA, _parameters

from scientific_raw.batch.runner import _sharpen_options, _StrictRecipeParams, run_batch
from scientific_raw.batch.schemas import BatchJobSpec
from scientific_raw.catalog import client
from scientific_raw.gui.state import DevelopParameters, sharpen_options_from_parameters
from scientific_raw.provenance.develop_recipe import create_recipe, read_recipe, write_recipe


def test_options_only_in_calibrated_mode_with_an_amount() -> None:
    assert sharpen_options_from_parameters(DevelopParameters(mode="standard")) is None
    assert (
        sharpen_options_from_parameters(DevelopParameters(mode="strict", sharpen_amount=0.5))
        is None
    )
    options = sharpen_options_from_parameters(
        DevelopParameters(mode="standard", sharpen_amount=0.5, sharpen_radius=1.5)
    )
    assert options == {
        "amount": 0.5,
        "method": "multiscale",
        "radius": 1.5,
        "noise_threshold": 2.0,
        "halo_limit": 0.8,
        "authorized": True,
    }
    with pytest.raises(ValueError, match="radius"):
        sharpen_options_from_parameters(DevelopParameters(mode="standard", sharpen_radius=3.0))


def test_recipe_parameters_keep_sharpening_and_old_recipes_have_none() -> None:
    session = asdict(
        DevelopParameters(mode="standard", sharpen_amount=0.4, sharpen_noise_threshold=3.0)
    )
    stored = _StrictRecipeParams.model_validate(session).model_dump()
    assert _sharpen_options(stored) == sharpen_options_from_parameters(
        DevelopParameters(mode="standard", sharpen_amount=0.4, sharpen_noise_threshold=3.0)
    )
    old = {k: v for k, v in session.items() if not k.startswith("sharpen_")}
    loaded = _StrictRecipeParams.model_validate(old).model_dump()
    assert loaded["sharpen_amount"] == 0 and _sharpen_options(loaded) is None
    assert DevelopParameters(**old).sharpen_amount == 0


def test_batch_applies_the_sharpening_of_the_recipe(monkeypatch, tmp_path) -> None:
    _, in_dir, out_dir = _setup_synthetic_batch(monkeypatch, tmp_path)
    monkeypatch.setenv(client.OFFLINE_VARIABLE, "1")
    identity = {"sha256": SOURCE_SHA, "manufacturer": CAMERA[0], "model": CAMERA[1]}
    recipe = tmp_path / "sharp.recipe"
    write_recipe(
        recipe,
        create_recipe(
            None,
            _parameters("dcp", mode="standard", sharpen_amount=0.8, denoise_strength=0.0),
            NO_ADJUSTMENTS,
            source_capture=identity,
            dcp_bytes=_dcp(),
        ),
    )
    assert read_recipe(recipe)[0].schema_version == "1.4.0"
    done = run_batch(
        BatchJobSpec.model_validate(
            {
                "recipe_path": str(recipe),
                "input": {"directory": str(in_dir)},
                "output": {"directory": str(out_dir)},
                "policy": {"accept_capture_deviations": True},
            }
        )
    )
    assert done.counts["succeeded"] == 2
    reports = [p.read_text(encoding="utf-8") for p in out_dir.rglob("*.json")]
    assert sum('"detail.sharpen"' in text for text in reports) >= 1
