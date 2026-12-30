"""Active-sensor coordinates: x right, y down, integer photosite centers."""

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path

import numpy as np

PATTERNS = {"RGGB", "BGGR", "GRBG", "GBRG"}


@dataclass(frozen=True)
class Geometry:
    height: int
    width: int
    cfa: str

    def __post_init__(self):
        if self.cfa not in PATTERNS or min(self.height, self.width) < 4:
            raise ValueError("Expected full active Bayer mosaic, >=4 x 4, explicit CFA")

    @property
    def center(self):
        return ((self.width - 1) / 2, (self.height - 1) / 2)

    def phase(self, channel):
        i = self.cfa.index(channel)
        return i % 2, i // 2


@dataclass
class Frame:
    mosaic: np.ndarray
    cfa: str
    valid: np.ndarray | None = None
    white_level: float | None = None

    def __post_init__(self):
        self.mosaic = np.asarray(self.mosaic)
        if self.mosaic.ndim != 2 or self.mosaic.dtype not in (np.float32, np.float64):
            raise ValueError("Provide a 2D linear black-subtracted float32/64 CFA mosaic")
        self.geometry = Geometry(*self.mosaic.shape, self.cfa)
        if self.valid is not None:
            self.valid = np.asarray(self.valid, dtype=bool)
            if self.valid.shape != self.mosaic.shape:
                raise ValueError("Invalid mask shape")
        if self.white_level is not None and (
            not np.isfinite(self.white_level) or self.white_level <= 0
        ):
            raise ValueError("Invalid white level")


@dataclass(frozen=True)
class Profile:
    geometry: Geometry
    red: tuple[float, ...] = (0.0,)
    blue: tuple[float, ...] = (0.0,)
    center: tuple[float, float] | None = None
    translation_red: tuple[float, float] = (0.0, 0.0)
    translation_blue: tuple[float, float] = (0.0, 0.0)
    source: str = "manual"
    metadata: dict = field(default_factory=dict)

    def __post_init__(self):
        center = self.geometry.center if self.center is None else tuple(self.center)
        object.__setattr__(self, "center", center)
        if (
            len(center) != 2
            or not np.all(np.isfinite(center))
            or not (0 <= center[0] < self.geometry.width and 0 <= center[1] < self.geometry.height)
        ):
            raise ValueError("Center must be inside active sensor")
        for c in ("red", "blue", "translation_red", "translation_blue"):
            v = tuple(float(x) for x in getattr(self, c))
            object.__setattr__(self, c, v)
            if not np.all(np.isfinite(v)) or (
                len(v) != 2 if c.startswith("translation") else not 1 <= len(v) <= 3
            ):
                raise ValueError(f"Invalid coefficients: {c}")
        # Radial and tangential eigenvalues of Jacobian; exact extrema in r² for degree <=2.
        for coeff in (self.red, self.blue):
            for weights in (np.ones(len(coeff)), 1 + 2 * np.arange(len(coeff))):
                a = np.pad(np.asarray(coeff) * weights, (0, 3 - len(coeff)))
                a[0] += 1
                points = [0.0, 1.0]
                if a[2] != 0 and 0 < -a[1] / (2 * a[2]) < 1:
                    points.append(-a[1] / (2 * a[2]))
                if min(a[0] + a[1] * t + a[2] * t * t for t in points) <= 0:
                    raise ValueError("Non-invertible radial transform")

    @property
    def radius(self):
        x, y = self.center
        g = self.geometry
        return float(np.hypot(max(x, g.width - 1 - x), max(y, g.height - 1 - y)))

    @property
    def identity(self):
        return not any((*self.red, *self.blue, *self.translation_red, *self.translation_blue))

    def map(self, channel, x, y):
        if channel == "G":
            return x, y
        if channel not in ("R", "B"):
            raise ValueError(channel)
        coeff = self.red if channel == "R" else self.blue
        tx, ty = self.translation_red if channel == "R" else self.translation_blue
        qx = x - self.center[0]
        qy = y - self.center[1]
        r2 = (qx * qx + qy * qy) / self.radius**2
        s = 0.0
        for k in reversed(coeff):
            s = s * r2 + k
        return x + qx * s + tx, y + qy * s + ty

    def to_dict(self):
        return {
            "schema_version": "1.0",
            "coordinate_system": "full_active_sensor_pixels",
            "mapping": "output_to_source",
            "reference_channel": "G",
            "radius_normalization": "farthest_corner",
            **asdict(self),
        }

    def save(self, path):
        Path(path).write_text(
            json.dumps(self.to_dict(), indent=2, allow_nan=False), encoding="utf8"
        )

    @classmethod
    def from_dict(cls, d):
        d = dict(d)
        for key, val in {
            "schema_version": "1.0",
            "coordinate_system": "full_active_sensor_pixels",
            "mapping": "output_to_source",
            "reference_channel": "G",
            "radius_normalization": "farthest_corner",
        }.items():
            if d.pop(key, None) != val:
                raise ValueError(f"Incompatible profile {key}")
        d["geometry"] = Geometry(**d["geometry"])
        return cls(**d)

    @classmethod
    def load(cls, path):
        return cls.from_dict(json.loads(Path(path).read_text(encoding="utf8")))


def manual_profile(
    geometry, red_px=0.0, blue_px=0.0, *, center=None, red_xy=(0.0, 0.0), blue_xy=(0.0, 0.0)
):
    p = Profile(geometry, center=center)
    return Profile(
        geometry,
        (red_px / p.radius,),
        (blue_px / p.radius,),
        center=p.center,
        translation_red=red_xy,
        translation_blue=blue_xy,
    )
