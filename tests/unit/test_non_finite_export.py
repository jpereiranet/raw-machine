"""Tests for M0-2: explicit rejection of NaN/Inf and float32 overflow in TIFF/JPEG exports."""

from __future__ import annotations

import json
import warnings
from pathlib import Path

import numpy as np
import pytest
import tifffile

from scientific_raw.core.buffers import ImageBuffer
from scientific_raw.core.domains import CoordinateSystem, Domain, Layout, WhiteBalanceState
from scientific_raw.core.errors import ErrorCode, ScientificRawError
from scientific_raw.core.metadata import Geometry, SignalDescriptor
from scientific_raw.export.jpeg import export_derived_jpeg
from scientific_raw.export.tiff import export_scientific_tiff


def _make_valid_buffer(*, dtype: str = "float64") -> ImageBuffer:
    np_dtype = np.float64 if dtype == "float64" else np.float32
    arr = np.linspace(0.0, 1.0, 4 * 4 * 3, dtype=np_dtype).reshape(4, 4, 3)
    desc = SignalDescriptor(
        domain=Domain.WORKING_LINEAR_RGB,
        layout=Layout.RGB,
        channels=("R", "G", "B"),
        unit="dimensionless",
        encoding="linear",
        white_balance_state=WhiteBalanceState.D50_ADAPTED,
        coordinate_system=CoordinateSystem.RECONSTRUCTED,
        geometry=Geometry(visible_size=(4, 4)),
        dtype=dtype,
    )
    return ImageBuffer(data=arr, descriptor=desc)


@pytest.mark.parametrize("bad_value", [np.nan, np.inf, -np.inf])
@pytest.mark.parametrize("encoding", ["uint16", "float32"])
def test_export_tiff_rejects_non_finite_without_silent_clipping(
    tmp_path: Path, bad_value: float, encoding: str
) -> None:
    buf = _make_valid_buffer(dtype="float32")
    buf.data[1, 2, 0] = bad_value  # simulate mutated/memmap corruption after construction
    out_path = tmp_path / f"bad_{encoding}.tif"

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        with pytest.raises(ScientificRawError) as exc_info:
            export_scientific_tiff(buf, out_path, encoding=encoding)

    assert exc_info.value.code == ErrorCode.INVALID_NUMERICAL_DOMAIN
    assert exc_info.value.details["non_finite_count"] == 1
    assert not out_path.exists()
    runtime_cast_warns = [w for w in caught if issubclass(w.category, RuntimeWarning)]
    assert runtime_cast_warns == []


@pytest.mark.parametrize("bad_value", [np.nan, np.inf, -np.inf])
def test_export_jpeg_rejects_non_finite_without_silent_clipping(
    tmp_path: Path, bad_value: float
) -> None:
    buf = _make_valid_buffer(dtype="float32")
    buf.data[0, 1, 2] = bad_value
    out_path = tmp_path / "bad.jpg"

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        with pytest.raises(ScientificRawError) as exc_info:
            export_derived_jpeg(buf, out_path, quality=90)

    assert exc_info.value.code == ErrorCode.INVALID_NUMERICAL_DOMAIN
    assert exc_info.value.details["non_finite_count"] == 1
    assert not out_path.exists()
    runtime_cast_warns = [w for w in caught if issubclass(w.category, RuntimeWarning)]
    assert runtime_cast_warns == []


def test_export_tiff_float32_rejects_float64_overflow(tmp_path: Path) -> None:
    buf = _make_valid_buffer(dtype="float64")
    buf.data[2, 2, 1] = 1e39  # finite in float64, overflows to +inf in float32
    out_path = tmp_path / "overflow.tif"

    with warnings.catch_warnings(record=True):
        warnings.simplefilter("ignore", RuntimeWarning)
        with pytest.raises(ScientificRawError) as exc_info:
            export_scientific_tiff(buf, out_path, encoding="float32")

    assert exc_info.value.code == ErrorCode.INVALID_NUMERICAL_DOMAIN
    assert exc_info.value.details["non_finite_count"] == 1
    assert not out_path.exists()


def test_export_metadata_records_zero_non_finite_fraction_and_rejects_bad_scale(
    tmp_path: Path,
) -> None:
    buf = _make_valid_buffer(dtype="float32")
    tif_path = tmp_path / "ok.tif"
    jpg_path = tmp_path / "ok.jpg"

    tif_meta = export_scientific_tiff(buf, tif_path, encoding="uint16")
    jpg_meta = export_derived_jpeg(buf, jpg_path, quality=90)
    assert tif_meta["non_finite_fraction"] == 0.0
    assert jpg_meta["non_finite_fraction"] == 0.0

    with tifffile.TiffFile(str(tif_path)) as tf:
        desc = json.loads(tf.pages[0].description)
        assert desc["non_finite_fraction"] == 0.0

    with pytest.raises(ScientificRawError) as exc_scale:
        export_scientific_tiff(
            buf,
            tmp_path / "bad_scale.tif",
            encoding="uint16",
            uint16_scale=float("nan"),
        )
    assert exc_scale.value.code == ErrorCode.INVALID_PARAMETER
