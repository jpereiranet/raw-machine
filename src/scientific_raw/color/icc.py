"""ICC v2 matrix/TRC profiles for the standard spaces scientific-raw writes.

The profiles are generated from the same matrices and tone curves that produce the pixels, so
the file declares exactly what was computed and no third-party ICC file is redistributed.
"""

from __future__ import annotations

import hashlib
import struct
from dataclasses import dataclass
from functools import cache
from typing import Any

import numpy as np

from scientific_raw.color.evaluator import D50_WHITE_XYZ, _bradford_adaptation_matrix
from scientific_raw.color.transforms import D65_WHITE_XYZ, xyz_d50_to_working_matrix
from scientific_raw.core.domains import Domain
from scientific_raw.core.metadata import SignalDescriptor

_CURVE_SAMPLES = 4096

_NAMES: dict[tuple[str, str], str] = {
    ("srgb", "trc"): "sRGB IEC61966-2.1 (scientific-raw)",
    ("srgb", "linear"): "sRGB linear (scientific-raw)",
    ("adobe_rgb", "trc"): "Compatible with Adobe RGB (1998) (scientific-raw)",
    ("adobe_rgb", "linear"): "Adobe RGB (1998) primaries, linear (scientific-raw)",
    ("prophoto", "trc"): "ProPhoto RGB ROMM (scientific-raw)",
    ("prophoto", "linear"): "ProPhoto RGB ROMM linear (scientific-raw)",
    ("xyz_d50", "linear"): "CIE XYZ D50 linear (scientific-raw)",
}


@dataclass(frozen=True)
class StandardProfile:
    """One generated profile and the space it declares."""

    color_space: str
    transfer: str
    name: str
    data: bytes

    @property
    def sha256(self) -> str:
        return hashlib.sha256(self.data).hexdigest()

    def describe(self) -> dict[str, Any]:
        return {
            "embedded": True,
            "name": self.name,
            "color_space": self.color_space,
            "transfer": self.transfer,
            "sha256": self.sha256,
        }


def _s15(value: float) -> bytes:
    return struct.pack(">i", int(round(float(value) * 65536.0)))


def _xyz_tag(xyz: np.ndarray) -> bytes:
    return b"XYZ \0\0\0\0" + b"".join(_s15(v) for v in xyz)


def _text_tag(text: str) -> bytes:
    return b"text\0\0\0\0" + text.encode("ascii") + b"\0"


def _desc_tag(text: str) -> bytes:
    ascii_text = text.encode("ascii") + b"\0"
    return (
        b"desc\0\0\0\0"
        + struct.pack(">I", len(ascii_text))
        + ascii_text
        + bytes(4 + 4)  # no Unicode description
        + bytes(2 + 1 + 67)  # no ScriptCode description
    )


def _curve_tag(color_space: str, transfer: str) -> bytes:
    """Device value to linear light, the inverse of ``apply_working_trc``."""
    head = b"curv\0\0\0\0"
    if transfer == "linear":
        return head + struct.pack(">I", 0)
    if color_space == "adobe_rgb":
        return head + struct.pack(">IH", 1, 563)  # u8Fixed8 gamma 563/256
    x = np.linspace(0.0, 1.0, _CURVE_SAMPLES)
    if color_space == "srgb":
        linear = np.where(x <= 0.04045, x / 12.92, ((x + 0.055) / 1.055) ** 2.4)
    else:
        linear = np.where(x < 1.0 / 32.0, x / 16.0, x**1.8)
    table = np.rint(linear * 65535.0).astype(">u2")
    return head + struct.pack(">I", _CURVE_SAMPLES) + table.tobytes()


def _colorants(color_space: str) -> np.ndarray:
    """Columns are the D50 XYZ of each device channel."""
    if color_space == "xyz_d50":
        return np.eye(3)
    return np.linalg.inv(xyz_d50_to_working_matrix(color_space))


def _build(color_space: str, transfer: str, name: str) -> bytes:
    colorants = _colorants(color_space)
    curve = _curve_tag(color_space, transfer)
    tags: list[tuple[bytes, bytes]] = [
        (b"desc", _desc_tag(name)),
        (b"cprt", _text_tag("Public domain (CC0). No rights reserved.")),
        (b"wtpt", _xyz_tag(D50_WHITE_XYZ)),
        (b"rXYZ", _xyz_tag(colorants[:, 0])),
        (b"gXYZ", _xyz_tag(colorants[:, 1])),
        (b"bXYZ", _xyz_tag(colorants[:, 2])),
        (b"rTRC", curve),
        (b"gTRC", curve),
        (b"bTRC", curve),
    ]
    if color_space in ("srgb", "adobe_rgb"):
        adaptation = _bradford_adaptation_matrix(D65_WHITE_XYZ, D50_WHITE_XYZ)
        tags.append((b"chad", b"sf32\0\0\0\0" + b"".join(_s15(v) for v in adaptation.ravel())))

    offset = 128 + 4 + 12 * len(tags)
    table = struct.pack(">I", len(tags))
    body = b""
    written: dict[bytes, int] = {}
    for signature, payload in tags:
        if payload not in written:  # identical curves share one block
            written[payload] = offset + len(body)
            body += payload + bytes(-len(payload) % 4)
        table += signature + struct.pack(">II", written[payload], len(payload))

    size = offset + len(body)
    header = struct.pack(">I4sI4s4s4s", size, bytes(4), 0x02400000, b"mntr", b"RGB ", b"XYZ ")
    header += struct.pack(">6H", 2026, 1, 1, 0, 0, 0)  # fixed date: same bytes on every run
    header += b"acsp"
    header += bytes(4 * 4 + 8)  # platform, flags, manufacturer, model, attributes
    header += struct.pack(">I", 0)  # perceptual rendering intent
    header += b"".join(_s15(v) for v in (0.9642, 1.0, 0.8249))
    header += bytes(128 - len(header))
    return header + table + body


@cache
def standard_profile(color_space: str, transfer: str) -> StandardProfile:
    """Profile for ``srgb``, ``adobe_rgb`` or ``prophoto`` (``trc``/``linear``) or ``xyz_d50``."""
    name = _NAMES[(color_space, transfer)]
    return StandardProfile(color_space, transfer, name, _build(color_space, transfer, name))


def profile_for_descriptor(descriptor: SignalDescriptor) -> StandardProfile | None:
    """The standard profile of a three-channel buffer; ``None`` when it is not a standard space."""
    if descriptor.domain == Domain.XYZ_D50:
        return standard_profile("xyz_d50", "linear")
    if descriptor.domain not in (Domain.WORKING_LINEAR_RGB, Domain.OUTPUT_ENCODED_RGB):
        return None
    color_space, _, transfer = str(descriptor.encoding).rpartition("_")
    if (color_space, transfer) not in _NAMES:
        return None
    return standard_profile(color_space, transfer)


def not_embedded(reason: str) -> dict[str, Any]:
    """Record for an export that carries no profile, with the reason."""
    return {"embedded": False, "reason": reason}
