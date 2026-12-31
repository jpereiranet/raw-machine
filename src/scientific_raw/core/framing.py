"""Framing: how the sensor image is cropped and turned for output.

Scientific data stays in sensor coordinates (RAW-DOM-002): CFA phase, masks, chart regions and
lens profiles are never rotated. A ``Framing`` is applied only to what is shown on screen and as
the last geometric step of a development. Both use the same transform, so they cannot disagree.

The crop is a rectangle of fractions of the sensor image and is applied first. The turn is one
LibRaw ``flip`` code: the capture orientation followed by the quarter turns of the user. Only
quarter turns and mirrors exist, so no pixel is ever interpolated (ADR-012).
Coordinates are continuous pixel coordinates ``(x, y)`` with y downwards, so a positive angle is
clockwise on screen.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace
from typing import Any

import numpy as np

from scientific_raw.core.crop import FULL, pixel_rect

# LibRaw ``sizes.flip``: bit 1 mirrors x, bit 2 mirrors y, bit 4 then swaps the axes.
# 0 is upright, 3 is 180 degrees, 5 is 90 degrees counterclockwise and 6 is 90 degrees clockwise.
_MIRROR_X, _MIRROR_Y, _SWAP = 1, 2, 4
_CLOCKWISE = _MIRROR_Y | _SWAP


def _linear(orientation: int) -> np.ndarray:
    mirror = np.diag(
        (-1.0 if orientation & _MIRROR_X else 1.0, -1.0 if orientation & _MIRROR_Y else 1.0)
    )
    return np.array([[0.0, 1.0], [1.0, 0.0]]) @ mirror if orientation & _SWAP else mirror


@dataclass(frozen=True)
class Framing:
    """Transform from the sensor image to the image the user sees and exports."""

    orientation: int = 0
    crop: tuple[float, float, float, float] | None = None  # left, top, width, height on sensor

    def __post_init__(self) -> None:
        if type(self.orientation) is not int or not 0 <= self.orientation <= 7:
            raise ValueError("Orientation must be a LibRaw flip code from 0 to 7")
        if self.crop is None:
            return
        left, top, width, height = self.crop
        if not (
            0.0 <= left < 1.0
            and 0.0 <= top < 1.0
            and 0.0 < width <= 1.0 - left + 1e-9
            and 0.0 < height <= 1.0 - top + 1e-9
        ):
            raise ValueError("The crop must be a rectangle of fractions inside the image")
        if tuple(self.crop) == FULL:
            object.__setattr__(self, "crop", None)

    @classmethod
    def from_capture(cls, orientation: object) -> Framing:
        """Framing that shows a capture upright; an unknown value leaves the sensor image."""
        known = type(orientation) is int and 0 <= orientation <= 7
        return cls(orientation=orientation if known else 0)  # type: ignore[arg-type]

    def cropped(self, crop: tuple[float, float, float, float] | None) -> Framing:
        """This framing with another crop of the sensor image, or none."""
        return replace(self, crop=None if crop is None else crop)

    def turned(self, quarter_turns: int) -> Framing:
        """This framing turned further, ``quarter_turns`` times 90 degrees clockwise."""
        if type(quarter_turns) is not int or not 0 <= quarter_turns <= 3:
            raise ValueError("The quarter turns must be an integer from 0 to 3")
        linear = _linear(self.orientation)
        for _ in range(quarter_turns):
            linear = _linear(_CLOCKWISE) @ linear
        code = next(c for c in range(8) if np.array_equal(_linear(c), linear))
        return replace(self, orientation=code)

    @property
    def is_identity(self) -> bool:
        return self.orientation == 0 and self.crop is None

    @property
    def mirrored(self) -> bool:
        return self.orientation in (1, 2, 4, 7)

    def matrix(self, width: float, height: float) -> np.ndarray:
        """3x3 affine matrix from sensor to output coordinates, for a sensor image size."""
        linear = _linear(self.orientation)
        matrix = np.eye(3)
        matrix[:2, :2] = linear
        matrix[:2, 2] = -(self._kept_corners(width, height) @ linear.T).min(axis=0)
        return matrix

    def _kept_corners(self, width: float, height: float) -> np.ndarray:
        """Sensor corners of the part that is kept, for a sensor image size."""
        left, top, w, h = FULL if self.crop is None else self.crop
        x0, y0 = left * width, top * height
        x1, y1 = x0 + w * width, y0 + h * height
        return np.array([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], dtype=np.float64)

    def output_size(self, width: float, height: float) -> tuple[float, float]:
        """Width and height of the framed image."""
        corners = self.to_output(self._kept_corners(width, height), width, height)
        size = corners.max(axis=0) - corners.min(axis=0)
        return float(size[0]), float(size[1])

    def to_output(self, points: Any, width: float, height: float) -> np.ndarray:
        """Map ``(N, 2)`` sensor coordinates to the framed image."""
        matrix = self.matrix(width, height)
        shown: np.ndarray = np.asarray(points, dtype=np.float64) @ matrix[:2, :2].T + matrix[:2, 2]
        return shown

    def to_sensor(self, points: Any, width: float, height: float) -> np.ndarray:
        """Map ``(N, 2)`` framed coordinates back to the sensor image of size width x height."""
        inverse = np.linalg.inv(self.matrix(width, height))
        return np.asarray(points, dtype=np.float64) @ inverse[:2, :2].T + inverse[:2, 2]

    def vector_to_sensor(self, x: float, y: float) -> tuple[float, float]:
        """A displacement seen on the framed image, as a sensor displacement."""
        linear = self.matrix(1.0, 1.0)[:2, :2]
        out = np.linalg.solve(linear, np.array([x, y], dtype=np.float64))
        return float(out[0]), float(out[1])

    def sensor_angle(self, output_angle: float = 0.0) -> float:
        """Sensor angle of a rectangle that looks turned ``output_angle`` degrees clockwise.

        A rectangle cannot be mirrored, so for a mirrored framing its own x axis points to the
        left of the screen; see ``rectangle_corners``.
        """
        sign = -1.0 if self.mirrored else 1.0
        x, y = self.vector_to_sensor(sign, 0.0)
        return math.degrees(math.atan2(y, x)) + sign * output_angle

    def rectangle_corners(self, corners: Any) -> np.ndarray:
        """Exchange left and right of ``(TL, TR, BR, BL)`` when the framing is mirrored."""
        points = np.asarray(corners, dtype=np.float64)
        return points[[1, 0, 3, 2]] if self.mirrored else points

    def order_quad(self, corners: Any, width: float, height: float) -> np.ndarray:
        """Order four sensor points clockwise from the top left corner as seen on screen."""
        shown = self.to_output(corners, width, height)
        sums, diffs = shown.sum(axis=1), shown[:, 1] - shown[:, 0]
        order = [sums.argmin(), diffs.argmin(), sums.argmax(), diffs.argmax()]
        return np.asarray(corners, dtype=np.float64)[order]

    def apply(self, array: np.ndarray) -> np.ndarray:
        """Crop and turn an ``(H, W, ...)`` array; a copy, unless the framing is the identity."""
        if self.is_identity:
            return array
        out = array
        if self.crop is not None:
            x0, y0, w, h = pixel_rect(self.crop, (array.shape[1], array.shape[0]))
            out = out[y0 : y0 + h, x0 : x0 + w]
        if self.orientation & _MIRROR_Y:
            out = out[::-1]
        if self.orientation & _MIRROR_X:
            out = out[:, ::-1]
        if self.orientation & _SWAP:
            out = out.swapaxes(0, 1)
        # A contiguous copy: a view would keep a temporary memory map open.
        return np.array(out, order="C", copy=True)

    def describe(self) -> dict[str, Any]:
        """Structured form for reports and agents."""
        return {
            "orientation_flip_code": self.orientation,
            "rotation_cw_degrees": {0: 0, 3: 180, 5: 270, 6: 90}.get(self.orientation),
            "mirrored": self.mirrored,
            "crop": None if self.crop is None else list(self.crop),
        }


SENSOR_FRAMING = Framing()
"""No turn: for internal developments whose coordinates must stay those of the sensor."""


def capture_framing(inspection: Any, quarter_turns: int = 0) -> Framing:
    """Framing of an inspected capture, or of no capture at all, with the turns of the user."""
    geometry = getattr(inspection, "geometry", None)
    return Framing.from_capture(getattr(geometry, "orientation", 0)).turned(quarter_turns)
