"""Calibration manifest loader, embedded DCP resolver, and ManifestProfileAdapter (H06)."""

from __future__ import annotations

import base64
import binascii
import json
import re
from pathlib import Path
from typing import Any

import numpy as np

from scientific_raw.color.dcp_parser import (
    TAG_BASELINE_EXPOSURE_OFFSET,
    TAG_CALIBRATION_ILLUMINANT_1,
    TAG_CALIBRATION_ILLUMINANT_2,
    TAG_COLOR_MATRIX_1,
    TAG_COLOR_MATRIX_2,
    TAG_DEFAULT_BLACK_RENDER,
    TAG_FORWARD_MATRIX_1,
    TAG_FORWARD_MATRIX_2,
    TAG_PROFILE_HUE_SAT_MAP_DATA_1,
    TAG_PROFILE_HUE_SAT_MAP_DIMS,
    TAG_PROFILE_LOOK_TABLE_DATA,
    TAG_PROFILE_LOOK_TABLE_DIMS,
    TAG_PROFILE_NAME,
    TAG_PROFILE_TONE_CURVE,
    TAG_UNIQUE_CAMERA_MODEL,
    BinaryDcpAdapter,
)
from scientific_raw.color.hue_sat_map import make_table
from scientific_raw.color.illuminants import DNG_ILLUMINANT_NAMES
from scientific_raw.color.profile import (
    EvaluatorContext,
    Matrix3x3,
    ProfileDefinition,
    identity_3x3,
    is_identity_hue_sat_map,
)
from scientific_raw.core.errors import ErrorCode, ScientificRawError
from scientific_raw.provenance.hashing import sha256_hex

_MAX_MANIFEST_BYTES = 32 * 1024 * 1024
_MAX_EMBEDDED_DCP_BYTES = 16 * 1024 * 1024


def _reject_non_finite(constant: str) -> Any:
    raise ScientificRawError(
        ErrorCode.INVALID_NUMERICAL_DOMAIN,
        f"Manifest contains non-finite JSON constant: {constant}",
    )


def load_manifest_json(
    path: Path | None = None,
    *,
    raw_text: str | None = None,
) -> tuple[dict[str, Any], str]:
    """Load and validate a camera-calibrations JSON manifest without allowing NaN/Inf."""
    if path is not None and path.suffix.lower() == ".recipe":
        from scientific_raw.provenance.develop_recipe import read_recipe

        _, manifest_bytes, _ = read_recipe(path)
        if manifest_bytes is None:
            raise ScientificRawError(
                ErrorCode.MISSING_CALIBRATION_CONTEXT, "The recipe does not include a CAL"
            )
        return load_manifest_json(raw_text=manifest_bytes.decode("utf-8"))
    if path is None and raw_text is None:
        raise ScientificRawError(
            ErrorCode.UNSUPPORTED_INPUT,
            "Either 'path' or 'raw_text' must be provided to load_manifest_json",
        )
    if path is not None:
        if not path.is_file():
            raise ScientificRawError(
                ErrorCode.UNSUPPORTED_INPUT,
                f"Manifest file does not exist: {path}",
            )
        raw_bytes = path.read_bytes()
        if len(raw_bytes) > _MAX_MANIFEST_BYTES:
            raise ScientificRawError(
                ErrorCode.INSUFFICIENT_MEMORY,
                f"Manifest size {len(raw_bytes)} exceeds limit {_MAX_MANIFEST_BYTES}",
            )
        text = raw_bytes.decode("utf-8")
    else:
        assert raw_text is not None
        text = raw_text
        raw_bytes = text.encode("utf-8")

    try:
        data = json.loads(text, parse_constant=_reject_non_finite)
    except ScientificRawError:
        raise
    except Exception as exc:
        raise ScientificRawError(
            ErrorCode.UNSUPPORTED_INPUT,
            f"Invalid calibration manifest JSON: {exc}",
        ) from exc

    if not isinstance(data, dict):
        raise ScientificRawError(
            ErrorCode.UNSUPPORTED_INPUT,
            "Calibration manifest root must be a JSON object",
        )

    schema_ver = str(data.get("schema_version", ""))
    if re.fullmatch(r"1\.(?:0|1|2|3)\.\d+", schema_ver) is None:
        raise ScientificRawError(
            ErrorCode.UNSUPPORTED_INPUT,
            f"Unsupported manifest schema_version {schema_ver!r}; "
            "expected '1.0.x', '1.1.x', '1.2.x' or '1.3.x'",
        )
    # 1.3 also covers the producer's partial exchange files (.col), which carry no profile.
    if schema_ver.startswith("1.3.") and data.get("manifest_stage") != "final":
        raise ScientificRawError(
            ErrorCode.UNSUPPORTED_INPUT,
            f"Manifest stage {data.get('manifest_stage')!r} is not a finished calibration; "
            "export a .cal from the producer and load that file",
        )

    return data, sha256_hex(raw_bytes)


def _verify_cross_hashes(manifest: dict[str, Any], expected_sha256: str | None) -> None:
    """Verify internal profile_sha256 consistency across profile, applicability, and vectors."""
    profile_sha = manifest.get("profile", {}).get("sha256")
    app_sha = manifest.get("applicability", {}).get("profile_sha256")

    refs = [h for h in (expected_sha256, profile_sha, app_sha) if h is not None]
    for tv in manifest.get("test_vectors", []):
        dcp_sha = tv.get("dcp_sha256")
        if dcp_sha is not None:
            refs.append(dcp_sha)

    if len(set(refs)) > 1:
        raise ScientificRawError(
            ErrorCode.PROFILE_HASH_MISMATCH,
            f"Inconsistent profile SHA-256 references in manifest: {sorted(set(refs))}",
            details={"hashes": sorted(set(refs))},
        )


def decode_embedded_dcp_bytes(
    manifest: dict[str, Any],
    *,
    max_bytes: int = _MAX_EMBEDDED_DCP_BYTES,
) -> bytes | None:
    """Decode and verify embedded_dcp_base64 in memory without writing temporary files."""
    profile = manifest.get("profile", {})
    if profile.get("storage") != "embedded_base64":
        return None

    b64_str = profile.get("embedded_dcp_base64")
    if not isinstance(b64_str, str) or not b64_str:
        raise ScientificRawError(
            ErrorCode.INCOMPLETE_PROFILE_PAYLOAD,
            "profile.storage='embedded_base64' requires non-empty embedded_dcp_base64",
        )

    try:
        raw_bytes = base64.b64decode(b64_str, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ScientificRawError(
            ErrorCode.INCOMPLETE_PROFILE_PAYLOAD,
            f"Invalid base64 in embedded_dcp_base64: {exc}",
        ) from exc

    if len(raw_bytes) > max_bytes:
        raise ScientificRawError(
            ErrorCode.INSUFFICIENT_MEMORY,
            f"Embedded DCP size {len(raw_bytes)} exceeds limit {max_bytes}",
        )

    expected_size = profile.get("size_bytes")
    if expected_size is not None and len(raw_bytes) != int(expected_size):
        raise ScientificRawError(
            ErrorCode.PROFILE_HASH_MISMATCH,
            f"Embedded DCP size {len(raw_bytes)} != declared size_bytes {expected_size}",
        )

    actual_sha = sha256_hex(raw_bytes)
    _verify_cross_hashes(manifest, actual_sha)
    return raw_bytes


def _parse_json_matrix(block: dict[str, Any], key: str) -> Matrix3x3:
    mat_obj = block.get(key)
    if not isinstance(mat_obj, dict) or "values" not in mat_obj:
        raise ScientificRawError(
            ErrorCode.INCOMPLETE_PROFILE_PAYLOAD,
            f"Missing matrix {key!r} in manifest profile",
        )
    vals = mat_obj["values"]
    if len(vals) != 3 or any(len(row) != 3 for row in vals):
        raise ScientificRawError(
            ErrorCode.INVALID_NUMERICAL_DOMAIN,
            f"Matrix {key!r} must be 3x3",
        )
    return (
        (float(vals[0][0]), float(vals[0][1]), float(vals[0][2])),
        (float(vals[1][0]), float(vals[1][1]), float(vals[1][2])),
        (float(vals[2][0]), float(vals[2][1]), float(vals[2][2])),
    )


def _extract_illuminants(
    profile_block: dict[str, Any],
) -> tuple[int | str | None, int | str | None]:
    illums = profile_block.get("calibration_illuminants")
    if isinstance(illums, list):
        ill1 = illums[0] if len(illums) >= 1 else None
        ill2 = illums[1] if len(illums) >= 2 else None
        return ill1, ill2
    if isinstance(illums, dict):
        i1 = illums.get("illuminant_1")
        i2 = illums.get("illuminant_2")
        return (
            i1.get("code") if isinstance(i1, dict) else i1,
            i2.get("code") if isinstance(i2, dict) else i2,
        )
    return None, None


def _check_binary_semantics(
    profile_block: dict[str, Any],
    dcp_bytes: bytes,
    cm1: Matrix3x3,
    fm1: Matrix3x3 | None,
    cm2: Matrix3x3 | None = None,
    fm2: Matrix3x3 | None = None,
) -> None:
    """Verify semantic equivalence between manifest profile JSON and binary DCP tags."""
    insp = BinaryDcpAdapter.inspect_bytes(dcp_bytes)
    tags = insp.tags

    if TAG_COLOR_MATRIX_1 not in tags:
        raise ScientificRawError(
            ErrorCode.PROFILE_SEMANTIC_MISMATCH,
            "Binary DCP missing ColorMatrix1 (50721)",
        )
    bin_cm1 = np.asarray(tags[TAG_COLOR_MATRIX_1], dtype=np.float64).reshape(3, 3)
    if not np.allclose(bin_cm1, np.asarray(cm1, dtype=np.float64), atol=1e-12, rtol=0.0):
        raise ScientificRawError(
            ErrorCode.PROFILE_SEMANTIC_MISMATCH,
            "ColorMatrix1 mismatch between manifest JSON and binary DCP",
        )

    if fm1 is not None:
        if TAG_FORWARD_MATRIX_1 not in tags:
            raise ScientificRawError(
                ErrorCode.PROFILE_SEMANTIC_MISMATCH,
                "Manifest declares ForwardMatrix1 but binary DCP lacks tag 50964",
            )
        bin_fm1 = np.asarray(tags[TAG_FORWARD_MATRIX_1], dtype=np.float64).reshape(3, 3)
        if not np.allclose(bin_fm1, np.asarray(fm1, dtype=np.float64), atol=1e-12, rtol=0.0):
            raise ScientificRawError(
                ErrorCode.PROFILE_SEMANTIC_MISMATCH,
                "ForwardMatrix1 mismatch between manifest JSON and binary DCP",
            )

    for label, tag, declared in (
        ("ColorMatrix2", TAG_COLOR_MATRIX_2, cm2),
        ("ForwardMatrix2", TAG_FORWARD_MATRIX_2, fm2),
    ):
        if (tag in tags) != (declared is not None):
            raise ScientificRawError(
                ErrorCode.PROFILE_SEMANTIC_MISMATCH,
                f"{label} is present in only one of manifest JSON and binary DCP",
            )
        if declared is not None and not np.allclose(
            np.asarray(tags[tag], dtype=np.float64).reshape(3, 3),
            np.asarray(declared, dtype=np.float64),
            atol=1e-12,
            rtol=0.0,
        ):
            raise ScientificRawError(
                ErrorCode.PROFILE_SEMANTIC_MISMATCH,
                f"{label} mismatch between manifest JSON and binary DCP",
            )

    if TAG_UNIQUE_CAMERA_MODEL in tags and profile_block.get("unique_camera_model") is not None:
        if tags[TAG_UNIQUE_CAMERA_MODEL] != profile_block["unique_camera_model"]:
            raise ScientificRawError(
                ErrorCode.PROFILE_SEMANTIC_MISMATCH,
                "UniqueCameraModel mismatch between manifest JSON and binary DCP",
            )

    if TAG_PROFILE_NAME in tags and profile_block.get("profile_name") is not None:
        if tags[TAG_PROFILE_NAME] != profile_block["profile_name"]:
            raise ScientificRawError(
                ErrorCode.PROFILE_SEMANTIC_MISMATCH,
                "ProfileName mismatch between manifest JSON and binary DCP",
            )

    # Check HueSatMap / LookTable presence consistency
    bin_has_hsm = TAG_PROFILE_HUE_SAT_MAP_DIMS in tags or TAG_PROFILE_HUE_SAT_MAP_DATA_1 in tags
    json_has_hsm = bool(profile_block.get("hue_sat_map", {}).get("present", False))
    if bin_has_hsm != json_has_hsm:
        raise ScientificRawError(
            ErrorCode.PROFILE_SEMANTIC_MISMATCH,
            f"HueSatMap presence mismatch (JSON={json_has_hsm}, binary={bin_has_hsm})",
        )

    bin_has_lt = TAG_PROFILE_LOOK_TABLE_DIMS in tags or TAG_PROFILE_LOOK_TABLE_DATA in tags
    json_has_lt = bool(profile_block.get("look_table", {}).get("present", False))
    if bin_has_lt != json_has_lt:
        raise ScientificRawError(
            ErrorCode.PROFILE_SEMANTIC_MISMATCH,
            f"LookTable presence mismatch (JSON={json_has_lt}, binary={bin_has_lt})",
        )

    json_illuminants = _extract_illuminants(profile_block)
    for number, tag, declared in zip(
        (1, 2),
        (TAG_CALIBRATION_ILLUMINANT_1, TAG_CALIBRATION_ILLUMINANT_2),
        json_illuminants,
        strict=True,
    ):
        if tag not in tags:
            continue
        code = int(tags[tag])
        if isinstance(declared, int):
            if code != declared:
                raise ScientificRawError(
                    ErrorCode.PROFILE_SEMANTIC_MISMATCH,
                    f"CalibrationIlluminant{number} mismatch between JSON and binary DCP",
                )
        elif isinstance(declared, str):
            mapped = DNG_ILLUMINANT_NAMES.get(code)
            if mapped is not None and mapped != declared:
                raise ScientificRawError(
                    ErrorCode.PROFILE_SEMANTIC_MISMATCH,
                    f"CalibrationIlluminant{number} mismatch "
                    f"(JSON={declared!r}, binary={mapped!r})",
                )

    if (
        TAG_BASELINE_EXPOSURE_OFFSET in tags
        and profile_block.get("baseline_exposure_offset_ev") is not None
    ):
        if (
            abs(
                float(tags[TAG_BASELINE_EXPOSURE_OFFSET])
                - float(profile_block["baseline_exposure_offset_ev"])
            )
            > 1e-12
        ):
            raise ScientificRawError(
                ErrorCode.PROFILE_SEMANTIC_MISMATCH,
                "BaselineExposureOffset mismatch between JSON and binary DCP",
            )

    if TAG_DEFAULT_BLACK_RENDER in tags and profile_block.get("default_black_render") is not None:
        if int(tags[TAG_DEFAULT_BLACK_RENDER]) != int(profile_block["default_black_render"]):
            raise ScientificRawError(
                ErrorCode.PROFILE_SEMANTIC_MISMATCH,
                "DefaultBlackRender mismatch between JSON and binary DCP",
            )

    if TAG_PROFILE_TONE_CURVE in tags:
        tc_block = profile_block.get("tone_curve", {})
        if tc_block.get("identity_verified") is True:
            if list(tags[TAG_PROFILE_TONE_CURVE]) != [0.0, 0.0, 1.0, 1.0]:
                raise ScientificRawError(
                    ErrorCode.PROFILE_SEMANTIC_MISMATCH,
                    "ToneCurve in binary DCP is not identity as declared in JSON",
                )


class ManifestProfileAdapter:
    """Adapt camera-calibrations manifest JSON (+ optional binary DCP) into ProfileDefinition."""

    @staticmethod
    def from_manifest(
        manifest: dict[str, Any],
        *,
        external_dcp_bytes: bytes | None = None,
    ) -> ProfileDefinition:
        """Build and validate a unified ProfileDefinition from a manifest dictionary."""
        _verify_cross_hashes(manifest, None)
        profile = manifest.get("profile")
        if not isinstance(profile, dict):
            raise ScientificRawError(
                ErrorCode.INCOMPLETE_PROFILE_PAYLOAD,
                "Manifest missing 'profile' object",
            )

        matrices = profile.get("matrices", {})
        cm1 = _parse_json_matrix(matrices, "color_matrix_1")
        fm1 = (
            _parse_json_matrix(matrices, "forward_matrix_1")
            if "forward_matrix_1" in matrices
            else None
        )
        cm2 = (
            _parse_json_matrix(matrices, "color_matrix_2") if "color_matrix_2" in matrices else None
        )
        fm2 = (
            _parse_json_matrix(matrices, "forward_matrix_2")
            if "forward_matrix_2" in matrices
            else None
        )

        embedded_bytes = decode_embedded_dcp_bytes(manifest)
        binary_integrity = "not_checked"
        semantic_equiv = "not_checked"

        if embedded_bytes is not None:
            _check_binary_semantics(profile, embedded_bytes, cm1, fm1, cm2, fm2)
            binary_integrity = "verified"
            semantic_equiv = "verified"

        if external_dcp_bytes is not None:
            ext_sha = sha256_hex(external_dcp_bytes)
            _verify_cross_hashes(manifest, ext_sha)
            _check_binary_semantics(profile, external_dcp_bytes, cm1, fm1, cm2, fm2)
            binary_integrity = "verified"
            semantic_equiv = "verified"

        # Build EvaluatorContext (v0.3.0 explicit block or v0.1/v0.2 fallback to identity AB/CC)
        ctx_raw = profile.get("evaluator_context")
        if isinstance(ctx_raw, dict):
            ab_raw = ctx_raw.get("analog_balance", identity_3x3())
            cc_raw = ctx_raw.get("camera_calibration", identity_3x3())
            src_w = ctx_raw.get("source_white_xyz")
            eval_ctx = EvaluatorContext(
                analog_balance=tuple(tuple(float(x) for x in r) for r in ab_raw),  # type: ignore[arg-type]
                analog_balance_source=str(
                    ctx_raw.get("analog_balance_source", "evaluator_default_identity")
                ),
                camera_calibration=tuple(tuple(float(x) for x in r) for r in cc_raw),  # type: ignore[arg-type]
                camera_calibration_source=str(
                    ctx_raw.get("camera_calibration_source", "evaluator_default_identity")
                ),
                source_white_xyz=(
                    (float(src_w[0]), float(src_w[1]), float(src_w[2]))
                    if src_w is not None
                    else None
                ),
                target_cct=(
                    float(ctx_raw["target_cct"]) if ctx_raw.get("target_cct") is not None else None
                ),
                apply_hue_sat_map=bool(ctx_raw.get("apply_hue_sat_map", True)),
                apply_look_table=bool(ctx_raw.get("apply_look_table", False)),
                apply_tone_curve=bool(ctx_raw.get("apply_tone_curve", False)),
                apply_baseline_exposure_offset=bool(
                    ctx_raw.get("apply_baseline_exposure_offset", False)
                ),
            )
        else:
            eval_ctx = EvaluatorContext()

        eff_neutral_raw = profile.get("evaluator_effective_camera_neutral")
        eff_neutral = (
            (float(eff_neutral_raw[0]), float(eff_neutral_raw[1]), float(eff_neutral_raw[2]))
            if eff_neutral_raw is not None
            else None
        )

        hsm = profile.get("hue_sat_map", {})
        hsm_present = bool(hsm.get("present", False))
        hsm_maps = hsm.get("maps", [])
        hsm_payload_present = bool(hsm_maps)
        if hsm_payload_present and all(
            isinstance(m, dict) and is_identity_hue_sat_map(m.get("values")) for m in hsm_maps
        ):
            hsm_present = hsm_payload_present = False
        tables: dict[int, Any] = {}
        if hsm_present and hsm_payload_present:
            for index, entry in enumerate(hsm_maps):
                tables[int(entry.get("illuminant_slot") or index + 1)] = make_table(
                    entry.get("dimensions_hsv") or hsm.get("dims"),
                    entry.get("values"),
                    entry.get("encoding"),
                )

        lt_present = bool(profile.get("look_table", {}).get("present", False))
        tc = profile.get("tone_curve", {})
        non_id_tc = bool(tc.get("present", False)) and not bool(tc.get("identity_verified", False))

        ill1_val, ill2_val = _extract_illuminants(profile)

        # The layer data only exists in the binary profile; its hash and semantics were verified above.
        look_table = tone_curve = None
        binary = external_dcp_bytes if external_dcp_bytes is not None else embedded_bytes
        if binary is not None and (lt_present or non_id_tc):
            from scientific_raw.color.dcp_parser import BinaryDcpAdapter

            parsed = BinaryDcpAdapter.to_profile_definition(binary)
            look_table, tone_curve = parsed.look_table, parsed.tone_curve

        return ProfileDefinition(
            profile_name=profile.get("profile_name"),
            unique_camera_model=profile.get("unique_camera_model"),
            calibration_illuminant_1=ill1_val,
            calibration_illuminant_2=ill2_val,
            color_matrix_1=cm1,
            forward_matrix_1=fm1,
            color_matrix_2=cm2,
            forward_matrix_2=fm2,
            effective_camera_neutral=eff_neutral,
            camera_neutral_source=profile.get("evaluator_camera_neutral_source"),
            evaluator_context=eval_ctx,
            has_hue_sat_map=hsm_present,
            hue_sat_map_payload_present=hsm_payload_present,
            hue_sat_map_1=tables.get(1),
            hue_sat_map_2=tables.get(2),
            has_look_table=lt_present,
            look_table=look_table,
            tone_curve=tone_curve,
            has_non_identity_tone_curve=non_id_tc,
            baseline_exposure_offset_ev=float(profile.get("baseline_exposure_offset_ev") or 0.0),
            default_black_render=(
                int(profile["default_black_render"])
                if profile.get("default_black_render") is not None
                else None
            ),
            profile_sha256=profile.get("sha256"),
            payload_source="structured_json",
            binary_integrity=binary_integrity,
            semantic_equivalence=semantic_equiv,
        )
