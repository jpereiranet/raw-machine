import pytest

from scientific_raw.core.errors import ScientificRawError
from scientific_raw.provenance.develop_recipe import RecipeCaptureAuthorization
from scientific_raw.workflows.pipeline import require_manifest_capture


def test_authorization_is_scoped_to_recipe_manifest_source_and_target():
    source, target, manifest_hash, recipe_hash = (c * 64 for c in "abcd")
    manifest = {"source_capture": {"sha256": source}}
    approval = RecipeCaptureAuthorization(
        recipe_sha256=recipe_hash,
        manifest_sha256=manifest_hash,
        source_capture_sha256=source,
        target_capture_sha256=target,
        accepted_deviations=True,
    )
    require_manifest_capture(
        manifest,
        target,
        authorization=approval,
        manifest_sha256=manifest_hash,
        recipe_sha256=recipe_hash,
    )
    for changed in (
        approval.model_copy(update={"target_capture_sha256": "e" * 64}),
        approval.model_copy(update={"source_capture_sha256": "e" * 64}),
        approval.model_copy(update={"manifest_sha256": "e" * 64}),
        approval.model_copy(update={"recipe_sha256": "e" * 64}),
        approval.model_copy(update={"accepted_deviations": False}),
    ):
        with pytest.raises(ScientificRawError):
            require_manifest_capture(
                manifest,
                target,
                authorization=changed,
                manifest_sha256=manifest_hash,
                recipe_sha256=recipe_hash,
            )
    with pytest.raises(ScientificRawError):
        require_manifest_capture(manifest, target, authorization=approval)
