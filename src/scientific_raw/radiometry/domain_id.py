"""Canonical raw_domain.id calculation matching camera-calibrations."""

from __future__ import annotations

from scientific_raw.provenance.hashing import canonical_sha256


def compute_raw_domain_id(
    *,
    source_kind: str = "RAW",
    channel_layout: str = "CFA",
    normalization_type: str = "common_denominator",
    radiometric_mode: str = "NORMALIZED_LINEAR",
    green_merge: str = "EQUAL_CHANNEL_MEAN",
    fit_input_domain: str = "linear_camera_rgb_unbalanced",
    normalization_policy: str = "dng_per_plane_max_black",
    negative_clipping: bool = False,
) -> str:
    """Compute canonical raw_domain.id per SR-SPEC-RAW §7."""
    decoder = "rawpy" if source_kind == "RAW" else "tifffile"
    convention = {
        "source_kind": source_kind,
        "channel_layout": channel_layout,
        "decoder": decoder,
        "normalization_policy": normalization_policy,
        "normalization_type": normalization_type,
        "radiometric_mode": radiometric_mode,
        "negative_clipping": negative_clipping,
        "green_merge": green_merge,
        "fit_input_domain": fit_input_domain,
    }
    digest = canonical_sha256(convention)[:8]
    layout_tag = "bayer" if channel_layout == "CFA" else channel_layout.lower()
    return f"{layout_tag}_{radiometric_mode.lower()}_{normalization_type}_{digest}_v1"
