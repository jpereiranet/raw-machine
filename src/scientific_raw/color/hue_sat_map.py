"""DNG 1.7.1.0 ProfileHueSatMap: trilinear HSV lookup in linear ProPhoto RGB (D50).

Port of the producer's reference (camera-calibrations ``profiles.dcp.hue_sat_map``), written
against an array module so that NumPy and CuPy run the same maths.

``clip_to_reference`` reproduces the reference exactly, clipping saturation and value to
[0, 1]. Without it, highlights above 1 and out-of-gamut (negative) components survive, and
a neutral table is an exact no-op.
"""

from __future__ import annotations

from typing import Any

import numpy as np

from scientific_raw.core.errors import ErrorCode, ScientificRawError
from scientific_raw.core.metadata import StrictModel

PROPHOTO_TO_XYZ_D50 = np.array(
    [
        [0.7976749, 0.1351917, 0.0313534],
        [0.2880402, 0.7118741, 0.0000857],
        [0.0000000, 0.0000000, 0.8252100],
    ],
    dtype=np.float64,
)
XYZ_D50_TO_PROPHOTO = np.linalg.inv(PROPHOTO_TO_XYZ_D50)
_CHUNK = 1 << 19


class HueSatTable(StrictModel):
    """Immutable table; ``data`` is flat in DNG order [value][hue][saturation][component]."""

    hue_divisions: int
    sat_divisions: int
    val_divisions: int
    data: tuple[float, ...]
    encoding: int = 0

    def array(self) -> np.ndarray:
        return np.asarray(self.data, dtype=np.float64).reshape(
            self.val_divisions, self.hue_divisions, self.sat_divisions, 3
        )


def make_table(dims: object, values: object, encoding: object = 0) -> HueSatTable:
    """Validate ``dims`` = (hue, saturation, value) divisions and the flat or nested values."""
    try:
        hue, sat, val = (int(v) for v in dims)  # type: ignore[attr-defined]
        data = np.asarray(values, dtype=np.float64).ravel()
        code = 0 if encoding is None else int(encoding)  # type: ignore[call-overload]
    except (TypeError, ValueError) as exc:
        raise ScientificRawError(
            ErrorCode.INCOMPLETE_PROFILE_PAYLOAD, f"Malformed HueSatMap: {exc}"
        ) from exc
    if (
        hue < 1
        or sat < 2
        or val < 1
        or data.size != hue * sat * val * 3
        or not np.all(np.isfinite(data))
        or code not in (0, 1)
    ):
        raise ScientificRawError(
            ErrorCode.INCOMPLETE_PROFILE_PAYLOAD,
            f"HueSatMap dimensions {(hue, sat, val)}, {data.size} values, encoding {code} are invalid",
        )
    return HueSatTable(
        hue_divisions=hue,
        sat_divisions=sat,
        val_divisions=val,
        data=tuple(data.tolist()),
        encoding=code,
    )


def blend_tables(first: HueSatTable, second: HueSatTable, weight_first: float) -> HueSatTable:
    """Dual-illuminant mix; DNG gives both tables the same dimensions."""
    if (first.hue_divisions, first.sat_divisions, first.val_divisions) != (
        second.hue_divisions,
        second.sat_divisions,
        second.val_divisions,
    ):
        raise ScientificRawError(
            ErrorCode.UNSUPPORTED_PROFILE_TAG, "The two HueSatMap tables differ in dimensions"
        )
    data = weight_first * np.asarray(first.data) + (1.0 - weight_first) * np.asarray(second.data)
    return first.model_copy(update={"data": tuple(data.tolist())})


def _matrix(xp: Any, pixels: Any, matrix: np.ndarray) -> Any:
    out = xp.empty_like(pixels)
    for row in range(3):
        out[:, row] = (
            pixels[:, 0] * float(matrix[row, 0])
            + pixels[:, 1] * float(matrix[row, 1])
            + pixels[:, 2] * float(matrix[row, 2])
        )
    return out


def _apply_block(xp: Any, xyz: Any, table: Any, encoding: int, clip_to_reference: bool) -> Any:
    rgb = _matrix(xp, xyz, XYZ_D50_TO_PROPHOTO)
    r, g, b = rgb[:, 0], rgb[:, 1], rgb[:, 2]
    v = xp.maximum(xp.maximum(r, g), b)
    delta = v - xp.minimum(xp.minimum(r, g), b)
    s = xp.where(v > 1e-12, delta / xp.maximum(v, 1e-12), 0.0)
    if clip_to_reference:
        s = xp.clip(s, 0.0, 1.0)
    safe = xp.where(delta > 1e-12, delta, 1.0)
    h = xp.where(
        v == r, ((g - b) / safe) % 6.0, xp.where(v == g, (b - r) / safe + 2.0, (r - g) / safe + 4.0)
    )
    h = xp.where(delta > 1e-12, h * 60.0, 0.0) % 360.0

    val_divs, hue_divs, sat_divs = table.shape[:3]
    use_srgb = val_divs > 1 and encoding == 1
    indexed = v
    if use_srgb:
        x = xp.maximum(v, 0.0)
        if clip_to_reference:
            x = xp.minimum(x, 1.0)
        indexed = xp.where(x <= 0.0031308, 12.92 * x, 1.055 * xp.power(x, 1.0 / 2.4) - 0.055)

    hue_at = h / 360.0 * hue_divs
    h0 = xp.floor(hue_at).astype(int)
    fh = (hue_at - h0)[:, None]
    h0 = h0 % hue_divs
    h1 = (h0 + 1) % hue_divs
    sat_at = xp.clip(s, 0.0, 1.0) * (sat_divs - 1)
    s0 = xp.clip(xp.floor(sat_at).astype(int), 0, sat_divs - 2)
    fs = (sat_at - s0)[:, None]

    def bilinear(vi: Any) -> Any:
        return (
            (1.0 - fh) * (1.0 - fs) * table[vi, h0, s0]
            + fh * (1.0 - fs) * table[vi, h1, s0]
            + (1.0 - fh) * fs * table[vi, h0, s0 + 1]
            + fh * fs * table[vi, h1, s0 + 1]
        )

    if val_divs == 1:
        change = bilinear(0)
    else:
        val_at = xp.clip(indexed, 0.0, 1.0) * (val_divs - 1)
        v0 = xp.clip(xp.floor(val_at).astype(int), 0, val_divs - 2)
        fv = (val_at - v0)[:, None]
        change = (1.0 - fv) * bilinear(v0) + fv * bilinear(v0 + 1)

    h_out = (h + change[:, 0]) % 360.0
    s_out = s * change[:, 1]
    # In-gamut colours stay in gamut; a colour already outside is not pulled inside.
    s_out = xp.clip(s_out, 0.0, 1.0 if clip_to_reference else xp.maximum(s, 1.0))
    scaled = indexed * change[:, 2]
    if clip_to_reference:
        scaled = xp.clip(scaled, 0.0, 1.0)
    if use_srgb:
        scaled = xp.maximum(scaled, 0.0)
        v_out = xp.where(scaled <= 0.04045, scaled / 12.92, xp.power((scaled + 0.055) / 1.055, 2.4))
    else:
        v_out = scaled

    chroma = v_out * s_out
    sextant = h_out / 60.0
    out = xp.empty_like(rgb)
    for channel, offset in enumerate((5.0, 3.0, 1.0)):
        k = (offset + sextant) % 6.0
        out[:, channel] = v_out - chroma * xp.clip(xp.minimum(k, 4.0 - k), 0.0, 1.0)
    result = _matrix(xp, out, PROPHOTO_TO_XYZ_D50)
    if clip_to_reference:
        return result
    # Black and below has no hue: keep those samples (noise floor) untouched.
    return xp.where((v > 0.0)[:, None], result, xyz)


def apply_hue_sat_table(
    xyz: Any, table: HueSatTable, *, xp: Any = np, clip_to_reference: bool = False
) -> Any:
    """Apply ``table`` to XYZ D50 samples of shape (..., 3); the result keeps shape and dtype."""
    flat = xp.asarray(xyz).reshape(-1, 3)
    values = xp.asarray(table.array())
    out = xp.empty_like(flat)
    for start in range(0, flat.shape[0], _CHUNK):
        block = flat[start : start + _CHUNK].astype(xp.float64)
        out[start : start + _CHUNK] = _apply_block(
            xp, block, values, table.encoding, clip_to_reference
        )
    return out.reshape(xyz.shape)
