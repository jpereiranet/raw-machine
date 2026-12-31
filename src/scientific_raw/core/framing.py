"""Framing: how the sensor image is turned (and later straightened and cropped) for output.

Scientific data stays in sensor coordinates (RAW-DOM-002): CFA phase, masks, chart regions and
lens profiles are never rotated. A ``Framing`` is applied only to what is shown on screen and as
the last geometric step of a development. Both use the same transform, so they cannot disagree.

Order of the transform: capture orientation, then a free rotation about the centre (the canvas
grows to hold the turned image), then a crop of that canvas. Coordinates are continuous pixel
coordinates ``(x, y)`` with y downwards, so a positive angle is clockwise on screen.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

import numpy as np

from scientific_raw.core.errors import ErrorCode, ScientificRawError

# LibRaw ``sizes.flip``: bit 1 mirrors x, bit 2 mirrors y, bit 4 then swaps the axes.
# 0 is upright, 3 is 180 degrees, 5 is 90 degrees counterclockwise and 6 is 90 degrees clockwise.
_MIRROR_X, _MIRROR_Y, _SWAP = 1, 2, 4


def _linear(orientation: int) -> np.ndarray:
    mirror = np.diag(
        (-1.0 if orientation & _MIRROR_X else 1.0, -1.0 if orientation & _MIRROR_Y else 1.0)
    )
    return np.array([[0.0, 1.0], [1.0, 0.0]]) @ mirror if orientation & _SWAP else mirror


@dataclass(frozen=True)
class Framing:
    """Transform from the sensor image to the image the user sees and exports."""

    orientation: int = 0
    angle_degrees: float = 0.0
    crop: tuple[float, float, float, float] | None = None  # x0, y0, x1, y1 as canvas fractions

    def __post_init__(self) -> None:
        if type(self.orientation) is not int or not 0 <= self.orientation <= 7:
            raise ValueError("Orientation must be a LibRaw flip code from 0 to 7")
        if not math.isfinite(self.angle_degrees):
            raise ValueError("The rotation angle must be finite")
        if self.crop is not None:
            x0, y0, x1, y1 = self.crop
            if not (0.0 <= x0 < x1 <= 1.0 and 0.0 <= y0 < y1 <= 1.0):
                raise ValueError("The crop must be an increasing rectangle of fractions")

    @classmethod
    def from_capture(cls, orientation: object) -> Framing:
        """Framing that shows a capture upright; an unknown value leaves the sensor image."""
        known = type(orientation) is int and 0 <= orientation <= 7
        return cls(orientation=orientation if known else 0)  # type: ignore[arg-type]

    @property
    def is_identity(self) -> bool:
        return self.orientation == 0 and self.angle_degrees == 0 and self.crop is None

    @property
    def mirrored(self) -> bool:
        return self.orientation in (1, 2, 4, 7)

    def matrix(self, width: float, height: float) -> np.ndarray:
        """3x3 affine matrix from sensor to output coordinates, for a sensor image size."""
        linear = _linear(self.orientation)
        if self.angle_degrees:
            rad = math.radians(self.angle_degrees)
            turn = np.array([[math.cos(rad), -math.sin(rad)], [math.sin(rad), math.cos(rad)]])
            linear = turn @ linear
        corners = np.array([(0, 0), (width, 0), (width, height), (0, height)]) @ linear.T
        low, high = corners.min(axis=0), corners.max(axis=0)
        offset = -low
        if self.crop is not None:
            offset = offset - (high - low) * self.crop[:2]
        matrix = np.eye(3)
        matrix[:2, :2] = linear
        matrix[:2, 2] = offset
        return matrix

    def output_size(self, width: float, height: float) -> tuple[float, float]:
        """Width and height of the framed image."""
        corners = self.to_output([(0, 0), (width, 0), (width, height), (0, height)], width, height)
        size = corners.max(axis=0) - corners.min(axis=0)
        if self.crop is not None:  # the corners span the whole canvas; keep the cropped part
            size = size * (self.crop[2] - self.crop[0], self.crop[3] - self.crop[1])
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
        """Turn an ``(H, W, ...)`` array; a copy, unless the framing is the identity.

        Only the lossless capture orientation is implemented. Free rotation and crop need an
        interpolation and mask policy that does not exist yet, so they are refused here.
        """
        if self.angle_degrees or self.crop is not None:
            raise ScientificRawError(
                ErrorCode.UNSUPPORTED_INPUT, "Free rotation and crop are not implemented yet"
            )
        if self.is_identity:
            return array
        out = array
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
            "angle_degrees": self.angle_degrees,
            "crop": None if self.crop is None else list(self.crop),
        }


SENSOR_FRAMING = Framing()
"""No turn: for internal developments whose coordinates must stay those of the sensor."""


def capture_framing(inspection: Any) -> Framing:
    """Framing of an inspected capture, or of no capture at all."""
    geometry = getattr(inspection, "geometry", None)
    return Framing.from_capture(getattr(geometry, "orientation", 0))
