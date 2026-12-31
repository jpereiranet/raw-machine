"""Every export in a standard color space carries its ICC profile."""

from __future__ import annotations

import io
import json
import struct
from pathlib import Path

import numpy as np
import pytest
import tifffile
from PIL import Image, ImageCms

from scientific_raw.color.icc import standard_profile
from scientific_raw.color.transforms import XyzToWorkingRgbOperator, xyz_d50_to_working_rgb
from scientific_raw.core.buffers import ImageBuffer
from scientific_raw.core.domains import Domain, Layout, WhiteBalanceState
from scientific_raw.core.metadata import Geometry, SignalDescriptor
from scientific_raw.export import export_derived_jpeg, export_scientific_tiff

_SPACES = [
    ("srgb", "trc"),
    ("srgb", "linear"),
    ("adobe_rgb", "trc"),
    ("adobe_rgb", "linear"),
    ("prophoto", "trc"),
    ("prophoto", "linear"),
    ("xyz_d50", "linear"),
]

# XYZ D50 of moderate colors inside the sRGB gamut, as a 1-row image.
_XYZ = np.array([[[0.9642, 1.0, 0.8249], [0.2, 0.2, 0.17], [0.30, 0.25, 0.10], [0.17, 0.19, 0.28]]])


def _buffer(data: np.ndarray, domain: Domain, encoding: str) -> ImageBuffer:
    layout, channels = {
        Domain.XYZ_D50: (Layout.XYZ, ("X", "Y", "Z")),
        Domain.WORKING_LINEAR_RGB: (Layout.RGB, ("R", "G", "B")),
        Domain.LINEAR_CAMERA_RGB: (Layout.LINEAR_RGB, ("R", "G", "B")),
    }[domain]
    height, width = data.shape[:2]
    return ImageBuffer(
        data=data,
        descriptor=SignalDescriptor(
            domain=domain,
            layout=layout,
            geometry=Geometry(visible_size=(height, width)),
            channels=channels,
            dtype=str(data.dtype),
            unit="relative",
            encoding=encoding,
            white_balance_state=WhiteBalanceState.D50_ADAPTED,
        ),
    )


def _space_buffer(space: str, transfer: str) -> ImageBuffer:
    if space == "xyz_d50":
        return _buffer(_XYZ.copy(), Domain.XYZ_D50, "linear")
    rgb = xyz_d50_to_working_rgb(_XYZ, color_space=space, apply_trc=transfer == "trc")
    return _buffer(rgb, Domain.WORKING_LINEAR_RGB, f"{space}_{transfer}")


def _srgb_through_profile(icc: bytes, values_u8: np.ndarray) -> np.ndarray:
    """What a color managed application shows: the embedded profile converted to sRGB."""
    converted = ImageCms.profileToProfile(
        Image.fromarray(values_u8, "RGB"),
        ImageCms.ImageCmsProfile(io.BytesIO(icc)),
        ImageCms.createProfile("sRGB"),
        renderingIntent=ImageCms.Intent.RELATIVE_COLORIMETRIC,
        outputMode="RGB",
    )
    assert converted is not None
    return np.asarray(converted, dtype=np.float64)


def _tags(icc: bytes) -> dict[bytes, bytes]:
    (count,) = struct.unpack_from(">I", icc, 128)
    entries = (struct.unpack_from(">4sII", icc, 132 + 12 * i) for i in range(count))
    return {signature: icc[offset : offset + size] for signature, offset, size in entries}


def _linearize(tag: bytes, values: np.ndarray) -> np.ndarray:
    (count,) = struct.unpack_from(">I", tag, 8)
    if count == 0:
        return values
    if count == 1:
        return values ** (struct.unpack_from(">H", tag, 12)[0] / 256.0)
    table = np.frombuffer(tag, dtype=">u2", count=count, offset=12) / 65535.0
    return np.interp(values, np.linspace(0.0, 1.0, count), table)


@pytest.mark.parametrize(("space", "transfer"), _SPACES)
def test_profile_tags_return_the_exported_values_to_xyz_d50(space: str, transfer: str) -> None:
    """Matrix/TRC evaluation of the profile, in float: pixels go back to the pipeline XYZ."""
    pixels = np.asarray(_space_buffer(space, transfer).data)
    tags = _tags(standard_profile(space, transfer).data)
    matrix = np.column_stack(
        [
            np.frombuffer(tags[s], dtype=">i4", offset=8) / 65536.0
            for s in (b"rXYZ", b"gXYZ", b"bXYZ")
        ]
    )
    np.testing.assert_allclose(_linearize(tags[b"rTRC"], pixels) @ matrix.T, _XYZ, atol=2e-4)


@pytest.mark.parametrize(("space", "transfer"), _SPACES)
def test_profile_reproduces_the_pipeline_colorimetry(space: str, transfer: str) -> None:
    pixels = np.asarray(_space_buffer(space, transfer).data)
    values = np.rint(np.clip(pixels, 0.0, 1.0) * 255.0).astype(np.uint8)
    profile = standard_profile(space, transfer)
    expected = xyz_d50_to_working_rgb(_XYZ, color_space="srgb", apply_trc=True) * 255.0
    shown = _srgb_through_profile(profile.data, values)
    # littleCMS works on 8-bit codes here, and linear codes are coarse in the shadows.
    tolerance = 4.0 if transfer == "linear" else 2.0
    np.testing.assert_allclose(shown, np.clip(expected, 0.0, 255.0), atol=tolerance)


@pytest.mark.parametrize(("space", "transfer"), _SPACES)
@pytest.mark.parametrize("encoding", ["float32", "uint16"])
def test_tiff_embeds_the_profile_of_its_space(
    tmp_path: Path, space: str, transfer: str, encoding: str
) -> None:
    path = tmp_path / "out.tif"
    meta = export_scientific_tiff(_space_buffer(space, transfer), path, encoding=encoding)
    profile = standard_profile(space, transfer)
    with tifffile.TiffFile(path) as tif:
        page = tif.pages[0]
        assert bytes(page.tags[34675].value) == profile.data
        assert json.loads(page.description)["icc_profile"] == meta["icc_profile"]
    assert meta["icc_profile"] == profile.describe()


@pytest.mark.parametrize(("space", "transfer"), _SPACES[:-1])
def test_jpeg_embeds_the_profile_of_its_space(tmp_path: Path, space: str, transfer: str) -> None:
    path = tmp_path / "out.jpg"
    meta = export_derived_jpeg(_space_buffer(space, transfer), path)
    with Image.open(path) as image:
        assert image.info["icc_profile"] == standard_profile(space, transfer).data
    assert meta["icc_profile"]["embedded"] is True


def test_camera_rgb_is_not_declared_as_a_standard_space(tmp_path: Path) -> None:
    buffer = _buffer(np.full((2, 2, 3), 0.5), Domain.LINEAR_CAMERA_RGB, "linear")
    meta = export_scientific_tiff(buffer, tmp_path / "camera.tif")
    with tifffile.TiffFile(tmp_path / "camera.tif") as tif:
        assert 34675 not in tif.pages[0].tags
    assert meta["icc_profile"] == {"embedded": False, "reason": "NOT_A_STANDARD_COLOR_SPACE"}


def test_rescaled_uint16_is_not_tagged(tmp_path: Path) -> None:
    meta = export_scientific_tiff(
        _space_buffer("srgb", "trc"), tmp_path / "out.tif", encoding="uint16", uint16_scale=1000.0
    )
    assert meta["icc_profile"] == {"embedded": False, "reason": "NONSTANDARD_UINT16_SCALE"}


def test_profiles_are_deterministic_and_named() -> None:
    profile = standard_profile("prophoto", "trc")
    standard_profile.cache_clear()
    assert standard_profile("prophoto", "trc").data == profile.data
    opened = ImageCms.ImageCmsProfile(io.BytesIO(profile.data))
    assert ImageCms.getProfileDescription(opened).strip() == profile.name


def test_pipeline_encoding_tags_select_a_profile() -> None:
    """The names written by color.xyz_to_working_rgb are the ones the exporters read."""
    assert XyzToWorkingRgbOperator.descriptor.output_domain == Domain.WORKING_LINEAR_RGB
    for space, transfer in _SPACES[:-1]:
        buffer = _space_buffer(space, transfer)
        assert buffer.descriptor.encoding == f"{space}_{transfer}"
