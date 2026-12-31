"""Common optical model: one set of equations for every lens-profile provider.

Pixel coordinates are continuous (pixel ``i`` has its centre at ``i + 0.5``) and
refer to the image in sensor orientation. Radii are normalised by a focal length
in pixels, stored in a :class:`Frame`. Each correction carries its own frame, so
distortion, TCA and vignetting may come from different providers.

Every map goes from destination (corrected) to source (as captured), which is the
direction needed to resample an image.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np


def _floats(value):
    """``value`` as a float array. A CuPy array stays on the GPU: the NumPy functions
    used here dispatch to CuPy, so the same equations serve both."""
    if type(value).__module__.split(".")[0] == "cupy":
        return value
    return np.asarray(value, float)


@dataclass(frozen=True)
class Frame:
    fx: float
    fy: float
    cx: float
    cy: float

    def normalise(self, x, y):
        return (_floats(x) - self.cx) / self.fx, (_floats(y) - self.cy) / self.fy

    def pixels(self, x, y):
        return x * self.fx + self.cx, y * self.fy + self.cy


@dataclass(frozen=True)
class RadialMap:
    """``e * ((1 + k1 r + k2 r^2 + k3 r^3 + k4 r^4 + k6 r^6) * (x, y) + tangential)``."""

    frame: Frame
    e: float = 1.0
    k1: float = 0.0
    k2: float = 0.0
    k3: float = 0.0
    k4: float = 0.0
    k6: float = 0.0
    p1: float = 0.0
    p2: float = 0.0

    def __call__(self, x_px, y_px):
        x, y = self.frame.normalise(x_px, y_px)
        r2 = x * x + y * y
        r = np.sqrt(r2)
        s = 1.0 + r * (self.k1 + r * (self.k2 + r * (self.k3 + r * (self.k4 + r2 * self.k6))))
        xs = self.e * (s * x + 2 * self.p1 * x * y + self.p2 * (r2 + 2 * x * x))
        ys = self.e * (s * y + self.p1 * (r2 + 2 * y * y) + 2 * self.p2 * x * y)
        return self.frame.pixels(xs, ys)


@dataclass(frozen=True)
class FisheyeMap:
    """Adobe fisheye model: ``r_d = theta + k1 theta^3 + k2 theta^5``, ``theta = atan(r)``."""

    frame: Frame
    k1: float = 0.0
    k2: float = 0.0

    def __call__(self, x_px, y_px):
        x, y = self.frame.normalise(x_px, y_px)
        r = np.hypot(x, y)
        theta = np.arctan(r)
        t2 = theta * theta
        rd = theta * (1.0 + t2 * (self.k1 + t2 * self.k2))
        s = np.where(r > 0, rd / np.where(r > 0, r, 1.0), 1.0)
        return self.frame.pixels(s * x, s * y)


@dataclass(frozen=True)
class Vignetting:
    """Light falloff ``1 + a1 r^2 + a2 r^4 + a3 r^6``, evaluated on the captured image."""

    frame: Frame
    a1: float = 0.0
    a2: float = 0.0
    a3: float = 0.0

    def falloff(self, x_px, y_px):
        x, y = self.frame.normalise(x_px, y_px)
        r2 = x * x + y * y
        return 1.0 + r2 * (self.a1 + r2 * (self.a2 + r2 * self.a3))

    def gain(self, x_px, y_px):
        """Multiplier for linear raw values at captured-image coordinates."""
        falloff = self.falloff(x_px, y_px)
        if np.any(falloff <= 0):
            raise ValueError("vignetting polynomial is not positive inside the requested area")
        return 1.0 / falloff


@dataclass(frozen=True)
class LensCorrection:
    distortion: RadialMap | FisheyeMap | None = None
    tca_red: RadialMap | None = None
    tca_blue: RadialMap | None = None
    vignetting: Vignetting | None = None

    def source_coordinates(self, x_px, y_px, channel: str = "g"):
        """Where to read channel ``r``, ``g`` or ``b`` for a corrected pixel.

        Distortion is applied first; TCA then acts on the distorted (green)
        position, as both Adobe and Lensfun define it.
        """
        if channel not in ("r", "g", "b"):
            raise ValueError(f"unknown channel: {channel!r}")
        if self.distortion is not None:
            x_px, y_px = self.distortion(x_px, y_px)
        tca = {"r": self.tca_red, "b": self.tca_blue}.get(channel)
        if tca is not None:
            x_px, y_px = tca(x_px, y_px)
        return _floats(x_px), _floats(y_px)


@dataclass(frozen=True)
class BlendedMap:
    """Weighted mean of calibrated maps (interpolation between calibration points)."""

    parts: tuple

    def __call__(self, x_px, y_px):
        x = y = 0.0
        for weight, part in self.parts:
            px, py = part(x_px, y_px)
            x, y = x + weight * px, y + weight * py
        return x, y


@dataclass(frozen=True)
class BlendedVignetting:
    parts: tuple

    def falloff(self, x_px, y_px):
        return sum(weight * part.falloff(x_px, y_px) for weight, part in self.parts)

    def gain(self, x_px, y_px):
        falloff = self.falloff(x_px, y_px)
        if np.any(falloff <= 0):
            raise ValueError("vignetting polynomial is not positive inside the requested area")
        return 1.0 / falloff
