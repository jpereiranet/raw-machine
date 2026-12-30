"""Common matrix DCP evaluator in float64 (SR-SPEC-DCP §2, DCP-002)."""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np

from scientific_raw.color.hue_sat_map import HueSatTable, apply_hue_sat_table, blend_tables
from scientific_raw.color.illuminants import (
    IlluminantMix,
    estimate_mix,
    illuminant_cct,
    weight_of_first,
)
from scientific_raw.color.profile import ProfileDefinition
from scientific_raw.core.errors import ErrorCode, ScientificRawError
from scientific_raw.execution.parallel import map_row_blocks

# Standard CIE D50 white point (Y=1.0)
D50_WHITE_XYZ = np.array([0.9642, 1.0, 0.8249], dtype=np.float64)

_BRADFORD = np.array(
    [
        [0.8951, 0.2664, -0.1614],
        [-0.7502, 1.7135, 0.0367],
        [0.0389, -0.0685, 1.0296],
    ],
    dtype=np.float64,
)


def _bradford_adaptation_matrix(src_white: np.ndarray, dst_white: np.ndarray) -> np.ndarray:
    """Compute 3x3 linear Bradford chromatic adaptation matrix."""
    src_cone = _BRADFORD @ src_white
    dst_cone = _BRADFORD @ dst_white
    if np.any(np.abs(src_cone) <= 1e-12):
        raise ScientificRawError(
            ErrorCode.INVALID_NUMERICAL_DOMAIN,
            "Source white produces near-zero cone response in Bradford adaptation",
        )
    scale = np.diag(dst_cone / src_cone)
    return np.linalg.inv(_BRADFORD) @ scale @ _BRADFORD


def _check_matrix_invertible(mat: np.ndarray, name: str) -> np.ndarray:
    if mat.shape != (3, 3) or not np.all(np.isfinite(mat)):
        raise ScientificRawError(
            ErrorCode.INVALID_NUMERICAL_DOMAIN,
            f"Matrix {name} must be finite 3x3",
        )
    det = float(np.linalg.det(mat))
    if abs(det) <= 1e-12:
        raise ScientificRawError(
            ErrorCode.INVALID_NUMERICAL_DOMAIN,
            f"Matrix {name} is singular (det={det})",
        )
    return mat


def compute_camera_neutral(
    color_matrix: np.ndarray,
    source_white_xyz: Sequence[float] | np.ndarray,
    *,
    analog_balance: np.ndarray | None = None,
    camera_calibration: np.ndarray | None = None,
) -> np.ndarray:
    """Compute CameraNeutral = AB @ CC @ CM @ w_src."""
    cm = _check_matrix_invertible(np.asarray(color_matrix, dtype=np.float64), "ColorMatrix")
    ab = (
        np.eye(3, dtype=np.float64)
        if analog_balance is None
        else np.asarray(analog_balance, dtype=np.float64)
    )
    cc = (
        np.eye(3, dtype=np.float64)
        if camera_calibration is None
        else np.asarray(camera_calibration, dtype=np.float64)
    )
    w = np.asarray(source_white_xyz, dtype=np.float64)
    if w.shape != (3,) or not np.all(np.isfinite(w)):
        raise ScientificRawError(
            ErrorCode.INVALID_NUMERICAL_DOMAIN,
            "source_white_xyz must be a finite 3-element vector",
        )
    neutral = ab @ cc @ cm @ w
    if np.any(neutral <= 0.0):
        raise ScientificRawError(
            ErrorCode.INVALID_NUMERICAL_DOMAIN,
            f"Derived CameraNeutral has non-positive components: {neutral.tolist()}",
        )
    return neutral


def _resolve_neutral(
    profile: ProfileDefinition,
    camera_neutral: Sequence[float] | np.ndarray | None,
    color_matrix_1: np.ndarray,
    analog_balance: np.ndarray,
    camera_calibration: np.ndarray,
) -> np.ndarray:
    ctx = profile.evaluator_context
    if camera_neutral is not None:
        neutral = np.asarray(camera_neutral, dtype=np.float64)
    elif profile.effective_camera_neutral is not None:
        neutral = np.asarray(profile.effective_camera_neutral, dtype=np.float64)
    elif ctx.source_white_xyz is not None:
        neutral = compute_camera_neutral(
            color_matrix_1,
            ctx.source_white_xyz,
            analog_balance=analog_balance,
            camera_calibration=camera_calibration,
        )
    else:
        raise ScientificRawError(
            ErrorCode.MISSING_CALIBRATION_CONTEXT,
            "No camera_neutral or source_white_xyz provided to evaluate DCP",
        )

    if neutral.shape != (3,) or not np.all(np.isfinite(neutral)) or np.any(neutral <= 0.0):
        raise ScientificRawError(
            ErrorCode.INVALID_NUMERICAL_DOMAIN,
            f"camera_neutral must be finite and strictly positive, got {neutral.tolist()}",
        )
    return neutral


def resolve_illuminant_mix(
    profile: ProfileDefinition,
    *,
    camera_neutral: Sequence[float] | np.ndarray | None = None,
    mode: str = "colorimetric",
) -> IlluminantMix | None:
    """Mix of the two matrix sets used for a shot; ``None`` when only set 1 applies.

    An explicit ``target_cct`` wins. Without it the temperature comes from the camera neutral,
    except in ``evaluator_reproduction``: there the producer's contract is that no requested
    temperature means set 1, which is how its test vectors were computed.
    """
    if profile.color_matrix_2 is None:
        return None
    ctx = profile.evaluator_context
    if ctx.target_cct is None and mode == "evaluator_reproduction":
        return None
    cct_1 = illuminant_cct(profile.calibration_illuminant_1)
    cct_2 = illuminant_cct(profile.calibration_illuminant_2)
    if ctx.target_cct is not None:
        weight = weight_of_first(cct_1, cct_2, ctx.target_cct)
        return IlluminantMix(weight, float(ctx.target_cct), "target_cct")
    ab = np.asarray(ctx.analog_balance, dtype=np.float64)
    cc = np.asarray(ctx.camera_calibration, dtype=np.float64)
    cm1 = _check_matrix_invertible(
        np.asarray(profile.color_matrix_1, dtype=np.float64), "ColorMatrix1"
    )
    cm2 = _check_matrix_invertible(
        np.asarray(profile.color_matrix_2, dtype=np.float64), "ColorMatrix2"
    )
    neutral = _resolve_neutral(profile, camera_neutral, cm1, ab, cc)
    return estimate_mix(neutral, cm1, cm2, cct_1, cct_2, camera_from_reference=ab @ cc)


def _mixed(
    first: object | None,
    second: object | None,
    mix: IlluminantMix | None,
    *,
    name: str,
) -> np.ndarray | None:
    """Interpolate a paired 3x3 matrix set; reject incomplete dual-illuminant pairs."""
    a = None if first is None else np.asarray(first, dtype=np.float64)
    b = None if second is None else np.asarray(second, dtype=np.float64)
    if mix is None:
        if a is None and b is not None:
            raise ScientificRawError(
                ErrorCode.INCOMPLETE_PROFILE_PAYLOAD,
                f"Profile provides {name}2 without {name}1",
            )
        return a
    if a is None and b is None:
        return None
    if a is None or b is None:
        missing = f"{name}1" if a is None else f"{name}2"
        present = f"{name}2" if a is None else f"{name}1"
        raise ScientificRawError(
            ErrorCode.INCOMPLETE_PROFILE_PAYLOAD,
            f"Dual-illuminant profile provides {present} without {missing}",
        )
    return mix.weight_first * a + (1.0 - mix.weight_first) * b


def without_hue_sat_map(profile: ProfileDefinition) -> ProfileDefinition:
    """The same profile with its HueSatMap switched off by the user."""
    context = profile.evaluator_context.model_copy(update={"apply_hue_sat_map": False})
    return profile.model_copy(update={"evaluator_context": context})


def resolve_hue_sat_table(
    profile: ProfileDefinition,
    *,
    camera_neutral: Sequence[float] | np.ndarray | None = None,
    mode: str = "colorimetric",
) -> HueSatTable | None:
    """Table that follows the matrix for this shot; ``None`` when there is nothing to apply."""
    if (
        mode == "matrix_only"
        or not profile.evaluator_context.apply_hue_sat_map
        or profile.hue_sat_map_1 is None
    ):
        return None
    if profile.hue_sat_map_2 is None:
        return profile.hue_sat_map_1
    mix = resolve_illuminant_mix(profile, camera_neutral=camera_neutral, mode=mode)
    if mix is None:
        return profile.hue_sat_map_1
    return blend_tables(profile.hue_sat_map_1, profile.hue_sat_map_2, mix.weight_first)


def apply_profile_hue_sat_map(
    xyz: np.ndarray,
    profile: ProfileDefinition,
    *,
    camera_neutral: Sequence[float] | np.ndarray | None = None,
    mode: str = "colorimetric",
) -> np.ndarray:
    """Second half of the DCP transform, applied to the matrix output (XYZ D50)."""
    table = resolve_hue_sat_table(profile, camera_neutral=camera_neutral, mode=mode)
    if table is None:
        return xyz
    exact = mode == "evaluator_reproduction"
    if xyz.ndim != 3:
        return apply_hue_sat_table(xyz, table, clip_to_reference=exact)
    out = np.empty_like(xyz)

    def _block(rows: slice) -> None:
        out[rows] = apply_hue_sat_table(xyz[rows], table, clip_to_reference=exact)

    map_row_blocks(_block, xyz.shape[0])
    return out


def compute_camera_to_xyz_d50_matrix(
    profile: ProfileDefinition,
    *,
    camera_neutral: Sequence[float] | np.ndarray | None = None,
    mode: str = "colorimetric",
) -> np.ndarray:
    """Compute 3x3 CameraToXYZ_D50 matrix in column-vector convention (DCP-002)."""
    if mode not in ("evaluator_reproduction", "colorimetric", "matrix_only", "dcp_specification"):
        raise ScientificRawError(
            ErrorCode.INVALID_PARAMETER,
            f"Unsupported DCP evaluation mode {mode!r}",
        )

    if mode in ("evaluator_reproduction", "colorimetric", "dcp_specification"):
        if profile.has_hue_sat_map and not profile.hue_sat_map_payload_present:
            raise ScientificRawError(
                ErrorCode.INCOMPLETE_PROFILE_PAYLOAD,
                "Profile declares HueSatMap present without map payload",
            )
        if profile.has_hue_sat_map and profile.hue_sat_map_1 is None:
            raise ScientificRawError(
                ErrorCode.INCOMPLETE_PROFILE_PAYLOAD,
                "Profile declares a HueSatMap without its table",
            )
        if mode == "dcp_specification" and (
            profile.has_look_table or profile.has_non_identity_tone_curve
        ):
            raise ScientificRawError(
                ErrorCode.UNSUPPORTED_PROFILE_TAG,
                "LookTable / non-identity ToneCurve not yet supported in H05",
            )

    ctx = profile.evaluator_context
    ab = _check_matrix_invertible(np.asarray(ctx.analog_balance, dtype=np.float64), "AnalogBalance")
    cc = _check_matrix_invertible(
        np.asarray(ctx.camera_calibration, dtype=np.float64), "CameraCalibration"
    )
    p_mat = ab @ cc
    p_inv = np.linalg.inv(p_mat)

    cm1 = _check_matrix_invertible(
        np.asarray(profile.color_matrix_1, dtype=np.float64), "ColorMatrix1"
    )

    neutral = _resolve_neutral(profile, camera_neutral, cm1, ab, cc)
    mix = resolve_illuminant_mix(profile, camera_neutral=neutral, mode=mode)

    fm1 = _mixed(profile.forward_matrix_1, profile.forward_matrix_2, mix, name="ForwardMatrix")
    if fm1 is not None:
        if fm1.shape != (3, 3) or not np.all(np.isfinite(fm1)):
            raise ScientificRawError(
                ErrorCode.INVALID_NUMERICAL_DOMAIN,
                "ForwardMatrix must be finite 3x3",
            )
        ref_neutral = p_inv @ neutral
        if np.any(ref_neutral <= 0.0):
            raise ScientificRawError(
                ErrorCode.INVALID_NUMERICAL_DOMAIN,
                f"ReferenceNeutral has non-positive components: {ref_neutral.tolist()}",
            )
        diag_inv = np.diag(1.0 / ref_neutral)
        return fm1 @ diag_inv @ p_inv

    # Fallback when ForwardMatrix is absent for all active illuminants (DCP-002)
    color_matrix = _mixed(profile.color_matrix_1, profile.color_matrix_2, mix, name="ColorMatrix")
    assert color_matrix is not None
    if mix is not None:
        # The white of this shot, not the one the profile was evaluated with.
        src_white = np.linalg.solve(p_mat @ color_matrix, neutral)
        src_white = src_white / src_white[1]
    else:
        src_white = (
            np.asarray(ctx.source_white_xyz, dtype=np.float64)
            if ctx.source_white_xyz is not None
            else D50_WHITE_XYZ
        )
    cat = _bradford_adaptation_matrix(src_white, D50_WHITE_XYZ)
    return cat @ np.linalg.inv(p_mat @ color_matrix)


def evaluate_camera_rgb_to_xyz_d50(
    rgb: np.ndarray,
    camera_to_xyz_d50: np.ndarray,
    *,
    dtype: str = "float64",
) -> np.ndarray:
    """Transform camera RGB (shape (..., 3)) to XYZ D50 without clipping."""
    if dtype not in ("float64", "float32"):
        raise ScientificRawError(
            ErrorCode.INVALID_PARAMETER,
            f"Unsupported dtype {dtype!r}; expected 'float64' or 'float32'",
        )
    arr = np.asarray(rgb)
    if arr.ndim != 3:
        arr = arr.astype(np.float64, copy=False)
    if arr.shape[-1] != 3:
        raise ScientificRawError(
            ErrorCode.UNSUPPORTED_INPUT,
            f"Expected last dimension 3 for RGB input, got shape {arr.shape}",
        )
    mat = np.asarray(camera_to_xyz_d50, dtype=np.float64)
    if arr.ndim == 3:
        out = np.empty(arr.shape, dtype=dtype)

        def _block(rows: slice) -> None:
            out[rows] = np.asarray(arr[rows], dtype=np.float64) @ mat.T

        map_row_blocks(_block, arr.shape[0])
        return out
    xyz = arr @ mat.T
    if dtype == "float32":
        return xyz.astype(np.float32)
    return xyz
