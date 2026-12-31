"""Calibration compatibility validator and correction authorization (H06, SR-SPEC-CAL)."""

from __future__ import annotations

from typing import Any, Literal

from scientific_raw.color.profile import ProfileDefinition
from scientific_raw.core.metadata import SensorMetadata, StrictModel

CheckStatus = Literal[
    "compatible",
    "conditional",
    "incompatible",
    "unverified",
    "not_applicable",
]

CorrectionPolicyState = Literal[
    "permitted",
    "requires_confirmation",
    "diagnostic_only",
    "forbidden",
    "already_applied",
    "unavailable",
]

# Explicitly observed RAW make/model and DCP UniqueCameraModel representations.
# This identifies a model only, not a sensor unit or equivalent RAW domain.
_CAMERA_MODEL_ALIASES = {
    ("NIKON CORPORATION", "NIKON D90", "NIKON CORPORATION NIKON D90"),
}


def _vendor_model_name(camera_make: str, camera_model: str) -> str:
    """The name Adobe and camera-calibrations write in ``UniqueCameraModel``: ``Nikon D90``.

    EXIF states the company (``NIKON CORPORATION``) and repeats the brand in the model
    (``NIKON D90``); the convention writes the brand once. Compared without case.
    """
    words = camera_model.split()
    brand = camera_make.split()[0].strip(",.")
    if words[0].casefold() == "pentax":
        return " ".join(words).casefold()  # the EXIF maker is Ricoh; Adobe uses the model alone
    if words[0].casefold() == brand.casefold():
        words = words[1:]
    return " ".join([brand, *words]).casefold()


def _match_one_name(
    camera_make: str | None,
    camera_model: str,
    unique_camera_model: str,
) -> str | None:
    """Return compatibility reason if RAW make/model matches DCP UniqueCameraModel."""
    if camera_model == unique_camera_model:
        return "CAMERA_MODEL_MATCH"
    if (camera_make, camera_model, unique_camera_model) in _CAMERA_MODEL_ALIASES:
        return "CAMERA_MODEL_REGISTERED_ALIAS_MATCH"
    if camera_make is not None:
        make_clean = camera_make.strip()
        model_clean = camera_model.strip()
        unique_clean = unique_camera_model.strip()
        if make_clean and model_clean and f"{make_clean} {model_clean}" == unique_clean:
            return "CAMERA_MODEL_MAKE_MODEL_MATCH"
        if (
            make_clean
            and model_clean
            and _vendor_model_name(make_clean, model_clean) == unique_clean.casefold()
        ):
            return "CAMERA_MODEL_VENDOR_NAME_MATCH"
    return None


def match_camera_model(
    camera_make: str | None,
    camera_model: str,
    unique_camera_model: str,
    exif_model: str | None = None,
) -> str | None:
    """Compatibility reason for either name of the camera: LibRaw's or the one in EXIF."""
    reason = _match_one_name(camera_make, camera_model, unique_camera_model)
    if reason is None and exif_model and exif_model != camera_model:
        if _match_one_name(camera_make, exif_model, unique_camera_model) is not None:
            return "CAMERA_MODEL_EXIF_NAME_MATCH"
    return reason


class CompatibilityCheck(StrictModel):
    """Single compatibility check entry."""

    id: str
    status: CheckStatus
    reason: str


class CorrectionDecision(StrictModel):
    """Authorization decision for a correction candidate."""

    id: str
    policy: CorrectionPolicyState
    reason: str


class CalibrationResolution(StrictModel):
    """Output contract of calibration resolution (SR-SPEC-CAL §5)."""

    manifest_id: str | None = None
    manifest_sha256: str | None = None
    mode: Literal["strict", "standard"]
    profile_source: str
    profile_semantics: str
    binding_status: CheckStatus
    binary_integrity: Literal["verified", "not_checked", "failed"]
    checks: tuple[CompatibilityCheck, ...]
    resolved_neutral: tuple[float, float, float] | None = None
    authorized_corrections: tuple[str, ...] = ()
    skipped_corrections: tuple[CorrectionDecision, ...] = ()
    claims: dict[str, bool]

    def binding_mismatch(self) -> str:
        """Reasons of the checks that make the binding incompatible."""
        return "; ".join(
            check.reason
            for check in self.checks
            if check.status == "incompatible" and check.id in ("camera_model", "raw_domain_id")
        )


def resolve_calibration(
    manifest: dict[str, Any] | None,
    manifest_sha256: str | None,
    *,
    profile: ProfileDefinition | None,
    sensor: SensorMetadata | None = None,
    raw_domain_id: str | None = None,
    mode: Literal["strict", "standard"] = "strict",
) -> CalibrationResolution:
    """Resolve profile source, camera/domain binding, and correction authorizations."""
    if manifest is None and profile is None:
        return CalibrationResolution(
            mode=mode,
            profile_source="none",
            profile_semantics="uncalibrated_camera_rgb",
            binding_status="not_applicable",
            binary_integrity="not_checked",
            checks=(),
            claims={"domain_equivalence": False, "independent_color_validation": False},
        )

    if manifest is None and profile is not None and profile.payload_source == "catalog":
        # Generic profile of the camera model, looked up with the RAW's own make and model.
        return CalibrationResolution(
            mode=mode,
            profile_source="catalog",
            profile_semantics="complex_profile" if profile.has_hue_sat_map else "catalog_generic",
            binding_status="conditional",
            binary_integrity=profile.binary_integrity,
            checks=(
                CompatibilityCheck(
                    id="catalog_profile",
                    status="conditional",
                    reason="CATALOG_CAMERA_MODEL_PROFILE_NOT_UNIT_CALIBRATION",
                ),
            ),
            claims={"domain_equivalence": False, "independent_color_validation": False},
        )

    if manifest is None and profile is not None:
        # DCP-only mode (CAL-005, CAL-T08, CAL-T12)
        return CalibrationResolution(
            mode=mode,
            profile_source="dcp_only",
            profile_semantics="dcp_standard_only",
            binding_status="unverified",
            binary_integrity=profile.binary_integrity,
            checks=(
                CompatibilityCheck(
                    id="dcp_only_mode",
                    status="unverified",
                    reason="NO_MANIFEST_CALIBRATION_TRANSFER_UNVERIFIED",
                ),
            ),
            resolved_neutral=profile.effective_camera_neutral,
            claims={"domain_equivalence": False, "independent_color_validation": False},
        )

    assert manifest is not None and profile is not None
    checks: list[CompatibilityCheck] = []

    if profile.binary_integrity == "verified":
        checks.append(
            CompatibilityCheck(
                id="profile_hash",
                status="compatible",
                reason="BINARY_HASH_AND_SEMANTICS_MATCH",
            )
        )
    else:
        checks.append(
            CompatibilityCheck(
                id="profile_hash",
                status="unverified",
                reason="NO_BINARY_BYTES_DECLARED_SHA256_ONLY",
            )
        )

    binding_status: CheckStatus = "unverified"
    if sensor is not None and sensor.camera_model is not None and profile.unique_camera_model:
        match_reason = match_camera_model(
            sensor.camera_make,
            sensor.camera_model,
            profile.unique_camera_model,
            sensor.camera_model_exif,
        )
        if match_reason is not None:
            checks.append(
                CompatibilityCheck(
                    id="camera_model",
                    status="compatible",
                    reason=match_reason,
                )
            )
            binding_status = "conditional"
        else:
            names = repr(sensor.camera_model)
            if sensor.camera_model_exif and sensor.camera_model_exif != sensor.camera_model:
                names += f" / EXIF {sensor.camera_model_exif!r}"
            checks.append(
                CompatibilityCheck(
                    id="camera_model",
                    status="incompatible",
                    reason=(
                        f"CAMERA_MODEL_MISMATCH ({names} "
                        f"!= {profile.unique_camera_model!r})"
                    ),
                )
            )
            binding_status = "incompatible"

    manifest_domain_id = manifest.get("raw_domain", {}).get("id")
    if raw_domain_id is not None and manifest_domain_id is not None:
        if raw_domain_id == manifest_domain_id:
            checks.append(
                CompatibilityCheck(
                    id="raw_domain_id",
                    status="compatible",
                    reason="RAW_DOMAIN_CONVENTION_MATCH",
                )
            )
        else:
            checks.append(
                CompatibilityCheck(
                    id="raw_domain_id",
                    status="incompatible",
                    reason=f"RAW_DOMAIN_MISMATCH ({raw_domain_id!r} != {manifest_domain_id!r})",
                )
            )
            binding_status = "incompatible"

    # Evaluate correction candidates strictly (CAL-007, CAL-008, CAL-T03, CAL-T04)
    skipped: list[CorrectionDecision] = []
    exp_norm = manifest.get("exposure_normalization", {})
    if isinstance(exp_norm, dict) and exp_norm:
        reusable = bool(exp_norm.get("reusable_for_other_captures", False))
        policy = str(exp_norm.get("application_policy", "requires_confirmation"))
        eff_policy: CorrectionPolicyState = (
            "requires_confirmation" if policy == "requires_confirmation" else "forbidden"
        )
        skipped.append(
            CorrectionDecision(
                id="exposure_gain_residual",
                policy=eff_policy,
                reason=(
                    "NOT_REUSABLE_AND_REQUIRES_CONFIRMATION"
                    if not reusable
                    else "REQUIRES_EXPLICIT_CONFIRMATION"
                ),
            )
        )

    for diag_key in (
        "tone_correction",
        "radiometric_linearization",
        "green_balance",
        "noise_statistics",
        "spatial_diagnostics",
    ):
        block = manifest.get(diag_key)
        if isinstance(block, dict):
            pol = str(block.get("application_policy", "diagnostic_only"))
            if pol in ("forbidden", "diagnostic_only", "not_requested", "unavailable"):
                skipped.append(
                    CorrectionDecision(
                        id=diag_key,
                        policy="forbidden" if pol == "forbidden" else "diagnostic_only",
                        reason=f"MANIFEST_POLICY_{pol.upper()}",
                    )
                )

    semantics = (
        "matrix_reproducible"
        if not profile.has_hue_sat_map and not profile.has_look_table
        else "complex_profile"
    )

    return CalibrationResolution(
        manifest_id=manifest.get("manifest_id"),
        manifest_sha256=manifest_sha256,
        mode=mode,
        profile_source="manifest",
        profile_semantics=semantics,
        binding_status=binding_status,
        binary_integrity=profile.binary_integrity,
        checks=tuple(checks),
        resolved_neutral=profile.effective_camera_neutral,
        authorized_corrections=(),
        skipped_corrections=tuple(skipped),
        claims={
            "domain_equivalence": (
                raw_domain_id is not None and raw_domain_id == manifest_domain_id
            ),
            "independent_color_validation": False,
        },
    )
