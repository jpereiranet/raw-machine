"""Unit tests for core domains, buffers, masks, and metadata."""

import numpy as np
import pytest

from scientific_raw.core import (
    CoordinateSystem,
    Domain,
    ErrorCode,
    Geometry,
    ImageBuffer,
    Layout,
    MaskSet,
    ScientificRawError,
    SignalDescriptor,
    WhiteBalanceState,
    resolve_domain,
)


def _make_descriptor(
    domain: Domain = Domain.NORMALIZED_LINEAR_CFA,
    dtype: str = "float64",
) -> SignalDescriptor:
    return SignalDescriptor(
        domain=domain,
        layout=Layout.BAYER,
        channels=("R", "G1", "G2", "B"),
        unit="dimensionless",
        encoding="linear",
        white_balance_state=WhiteBalanceState.UNBALANCED,
        coordinate_system=CoordinateSystem.RAW_VISIBLE,
        geometry=Geometry(visible_size=(4, 4)),
        dtype=dtype,
    )


def test_resolve_domain_aliases_exact() -> None:
    assert resolve_domain("linear_cfa_normalized") == Domain.NORMALIZED_LINEAR_CFA
    assert resolve_domain("linear_camera_rgb_unbalanced") == Domain.LINEAR_CAMERA_RGB
    assert resolve_domain("xyz_d50_relative") == Domain.XYZ_D50

    with pytest.raises(ScientificRawError) as exc_info:
        resolve_domain("LINEAR_CFA_NORMALIZED")  # heuristic case folding forbidden
    assert exc_info.value.code == ErrorCode.DOMAIN_MISMATCH


def test_image_buffer_preserves_negative_and_above_one() -> None:
    arr = np.array([[-0.05, 0.25], [0.98, 1.25]], dtype=np.float64)
    masks = MaskSet(
        negative=arr < 0.0,
        saturated=np.array([[False, False], [False, True]], dtype=np.bool_),
    )
    buf = ImageBuffer(data=arr, descriptor=_make_descriptor(), masks=masks)
    assert buf.data[0, 0] == pytest.approx(-0.05)
    assert buf.data[1, 1] == pytest.approx(1.25)
    assert buf.masks is not None
    assert buf.masks.invalid_fraction() == 0.0


def test_image_buffer_rejects_nan_inf_and_dtype_mismatch() -> None:
    nan_arr = np.array([[0.1, np.nan], [0.2, 0.3]], dtype=np.float64)
    with pytest.raises(ScientificRawError) as exc_nan:
        ImageBuffer(data=nan_arr, descriptor=_make_descriptor())
    assert exc_nan.value.code == ErrorCode.INVALID_NUMERICAL_DOMAIN

    inf_arr = np.array([[0.1, np.inf], [-np.inf, 0.3]], dtype=np.float64)
    with pytest.raises(ScientificRawError) as exc_inf:
        ImageBuffer(data=inf_arr, descriptor=_make_descriptor())
    assert exc_inf.value.code == ErrorCode.INVALID_NUMERICAL_DOMAIN

    f32_arr = np.ones((2, 2), dtype=np.float32)
    with pytest.raises(ScientificRawError) as exc_dtype:
        ImageBuffer(data=f32_arr, descriptor=_make_descriptor(dtype="float64"))
    assert exc_dtype.value.code == ErrorCode.INVALID_NUMERICAL_DOMAIN


def test_mask_shape_mismatch_rejected() -> None:
    arr = np.ones((4, 4), dtype=np.float64)
    bad_mask = MaskSet(saturated=np.zeros((2, 2), dtype=np.bool_))
    with pytest.raises(ScientificRawError) as exc_info:
        ImageBuffer(data=arr, descriptor=_make_descriptor(), masks=bad_mask)
    assert exc_info.value.code == ErrorCode.INVALID_NUMERICAL_DOMAIN
