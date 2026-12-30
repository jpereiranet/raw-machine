import pytest

from scientific_raw.provenance.recipe_adjustments import validate_recipe_adjustments


def test_adjustments_require_original_evidence_and_values():
    source, manifest = "a" * 64, "b" * 64
    adjustments = {
        "neutral": [1.0, 0.8, 0.7],
        "tone_nodes": None,
        "exposure_gain": 1.2,
        "wb_evidence": {
            "capture_sha256": source,
            "manifest_sha256": manifest,
            "neutral": [1.0, 0.8, 0.7],
        },
        "tone_evidence": {
            "capture_sha256": source,
            "manifest_sha256": manifest,
            "model": "scalar_gain",
            "gain": 1.2,
        },
    }
    validate_recipe_adjustments(adjustments, source_sha256=source, manifest_sha256=manifest)
    for modified in (
        {**adjustments, "neutral": [1.0, 0.8, 0.6]},
        {**adjustments, "tone_evidence": None},
        {**adjustments, "tone_nodes": [[0, 1], [0, 1]]},
        {**adjustments, "exposure_gain": float("nan")},
    ):
        with pytest.raises(ValueError):
            validate_recipe_adjustments(modified, source_sha256=source, manifest_sha256=manifest)
    with pytest.raises(ValueError):
        validate_recipe_adjustments(adjustments, source_sha256="c" * 64, manifest_sha256=manifest)
