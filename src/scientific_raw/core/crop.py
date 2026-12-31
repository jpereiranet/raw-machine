"""Geometry of the crop rectangle, in whole pixels of the sensor image (ADR-012).

A rectangle is ``(x0, y0, width, height)``. It is stored as fractions of the sensor image,
so that the reduced preview and the full development use the same crop. Aspect ratios are
chosen by the shape the rectangle already has, so the capture orientation never matters here:
turning the image turns the ratio with it.
"""

from __future__ import annotations

import math
from typing import Any

Rect = tuple[int, int, int, int]
Fractions = tuple[float, float, float, float]  # left, top, width, height

MIN_SIZE = 16  # pixels of the sensor image
FULL: Fractions = (0.0, 0.0, 1.0, 1.0)
PRESETS: dict[str, tuple[int, int]] = {
    "1:1": (1, 1),
    "3:2": (3, 2),
    "4:3": (4, 3),
    "5:4": (5, 4),
    "16:9": (16, 9),
}
RATIO_KEYS = ("free", "original", *PRESETS)
HANDLES = ("tl", "t", "tr", "r", "br", "b", "bl", "l")
CORNERS = ("tl", "tr", "br", "bl")


FRAMING_PARAMETERS = (
    "rotate_quarter_turns",
    "crop_enabled",
    "crop_left",
    "crop_top",
    "crop_width",
    "crop_height",
)
"""Parameters that change what is shown and exported, but no developed or measured value."""


def crop_from_parameters(params: Any) -> Fractions | None:
    """The crop to apply, as fractions of the sensor image."""
    if not params.crop_enabled:
        return None
    return params.crop_left, params.crop_top, params.crop_width, params.crop_height


def set_crop_parameters(params: Any, crop: Fractions | None) -> None:
    params.crop_enabled = crop is not None
    params.crop_left, params.crop_top, params.crop_width, params.crop_height = crop or FULL


def pixel_rect(fractions: Fractions, size: tuple[int, int]) -> Rect:
    """Whole pixels of an image of ``size`` (width, height) covered by the fractions.

    The width does not depend on the position, so equal sides stay equal. The values are
    rounded twice to hide the binary error of ``n / size * size``.
    """
    left, top, width, height = fractions
    full_w, full_h = size

    def whole(value: float) -> int:
        return round(round(value, 6))

    w = min(max(whole(width * full_w), 1), full_w)
    h = min(max(whole(height * full_h), 1), full_h)
    x0 = min(max(whole(left * full_w), 0), full_w - w)
    y0 = min(max(whole(top * full_h), 0), full_h - h)
    return x0, y0, w, h


def to_fractions(rect: Rect, size: tuple[int, int]) -> Fractions | None:
    """Fractions of a pixel rectangle; ``None`` when it is the whole image."""
    x0, y0, w, h = rect
    full_w, full_h = size
    if (x0, y0, w, h) == (0, 0, full_w, full_h):
        return None
    return x0 / full_w, y0 / full_h, w / full_w, h / full_h


def ratio_for(key: str, rect: Rect, size: tuple[int, int]) -> tuple[int, int] | None:
    """Ratio (width, height) on the sensor for a combo entry; ``None`` when it is free.

    A preset follows the shape of the current rectangle: wide stays wide, tall stays tall.
    A square rectangle follows the shape of the image.
    """
    if key == "free":
        return None
    if key == "original":
        long_side, short_side = max(size), min(size)
    else:
        long_side, short_side = PRESETS[key]
    divisor = math.gcd(long_side, short_side)
    long_side, short_side = long_side // divisor, short_side // divisor
    _, _, width, height = rect
    tall = height > width or (height == width and size[1] > size[0])
    return (short_side, long_side) if tall else (long_side, short_side)


def fits_ratio(key: str, rect: Rect, size: tuple[int, int]) -> bool:
    """Whether a rectangle has the shape of a combo entry, within half a pixel."""
    ratio = ratio_for(key, rect, size)
    if ratio is None:
        return True
    a, b = ratio
    return abs(rect[2] * b - rect[3] * a) <= max(a, b) // 2


def match_ratio(rect: Rect | None, size: tuple[int, int]) -> str:
    """The combo entry that a stored crop corresponds to; ``free`` if none."""
    if rect is None:
        return "free"
    return next((key for key in (*PRESETS, "original") if fits_ratio(key, rect, size)), "free")


def _sized(width: float, ratio: tuple[int, int], avail_w: int, avail_h: int) -> tuple[int, int]:
    """Whole sides near ``width`` in ``ratio`` that fit; exact when the ratio is a small one."""
    a, b = ratio
    if max(a, b) <= 32:
        smallest = math.ceil(MIN_SIZE / min(a, b))
        largest = min(avail_w // a, avail_h // b)
        k = min(max(math.floor(width / a + 0.5), smallest), largest)
        return max(k, 1) * a, max(k, 1) * b
    w = max(width, MIN_SIZE, MIN_SIZE * a / b)
    w = min(w, avail_w, avail_h * a / b)
    return max(round(w), 1), max(min(round(w * b / a), avail_h), 1)


def _around(center: tuple[float, float], w: int, h: int, size: tuple[int, int]) -> Rect:
    x0 = min(max(round(center[0] - w / 2), 0), size[0] - w)
    y0 = min(max(round(center[1] - h / 2), 0), size[1] - h)
    return x0, y0, w, h


def fit_ratio(rect: Rect, ratio: tuple[int, int], size: tuple[int, int]) -> Rect:
    """The same centre and area in another ratio, made smaller if it does not fit."""
    x0, y0, w, h = rect
    width = math.sqrt(w * h * ratio[0] / ratio[1])
    new_w, new_h = _sized(width, ratio, *size)
    return _around((x0 + w / 2, y0 + h / 2), new_w, new_h, size)


def swapped(rect: Rect, size: tuple[int, int]) -> Rect:
    """Width and height exchanged about the centre, made smaller if it does not fit."""
    x0, y0, w, h = rect
    scale = min(1.0, size[0] / h, size[1] / w)
    new_w, new_h = max(round(h * scale), 1), max(round(w * scale), 1)
    return _around((x0 + w / 2, y0 + h / 2), new_w, new_h, size)


def moved(rect: Rect, dx: float, dy: float, size: tuple[int, int]) -> Rect:
    x0, y0, w, h = rect
    return (
        min(max(round(x0 + dx), 0), size[0] - w),
        min(max(round(y0 + dy), 0), size[1] - h),
        w,
        h,
    )


def resized(
    rect: Rect,
    handle: str,
    point: tuple[float, float],
    ratio: tuple[int, int] | None,
    size: tuple[int, int],
) -> Rect:
    """Drag a side or corner of ``rect`` to ``point``; a fixed ratio moves corners only."""
    x0, y0, w, h = rect
    x1, y1 = x0 + w, y0 + h
    full_w, full_h = size
    min_w, min_h = min(MIN_SIZE, full_w), min(MIN_SIZE, full_h)
    px, py = point
    if ratio is None:
        if "l" in handle:
            x0 = min(max(round(px), 0), x1 - min_w)
        if "r" in handle:
            x1 = max(min(round(px), full_w), x0 + min_w)
        if "t" in handle:
            y0 = min(max(round(py), 0), y1 - min_h)
        if "b" in handle:
            y1 = max(min(round(py), full_h), y0 + min_h)
        return x0, y0, x1 - x0, y1 - y0
    if handle not in CORNERS:
        return rect
    # The opposite corner stays where it is.
    sx, sy = 1 if "r" in handle else -1, 1 if "b" in handle else -1
    ax, ay = x0 if sx > 0 else x1, y0 if sy > 0 else y1
    avail_w, avail_h = full_w - ax if sx > 0 else ax, full_h - ay if sy > 0 else ay
    wanted = max(sx * (px - ax), sy * (py - ay) * ratio[0] / ratio[1], 0.0)
    wanted = min(wanted, avail_w, avail_h * ratio[0] / ratio[1])
    new_w, new_h = _sized(wanted, ratio, avail_w, avail_h)
    if new_w > avail_w or new_h > avail_h or new_w < min_w or new_h < min_h:
        return rect
    return (ax if sx > 0 else ax - new_w), (ay if sy > 0 else ay - new_h), new_w, new_h
