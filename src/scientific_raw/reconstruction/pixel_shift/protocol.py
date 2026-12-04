"""Multiframe pixel-shift protocol contract (SR-SPEC-PS)."""

from __future__ import annotations

from typing import Literal

from scientific_raw.core.metadata import StrictModel


class CameraProtocol(StrictModel):
    """Versioned pixel-shift acquisition protocol (PS-001)."""

    protocol_id: str
    status: Literal["synthetic_reference", "experimental", "verified"]
    coordinate_order: Literal["x_y"] = "x_y"
    mapping: Literal["sample_to_reference"] = "sample_to_reference"
    units: Literal["native_pixel", "fine_grid_pixel"] = "native_pixel"
    output_scale: int = 1
    shifts: tuple[tuple[int, int], ...]
    expected_phases_per_position: dict[str, int]


GENERIC_BAYER_4PHASE_V1 = CameraProtocol(
    protocol_id="generic_bayer_4phase_v1",
    status="synthetic_reference",
    coordinate_order="x_y",
    mapping="sample_to_reference",
    units="native_pixel",
    output_scale=1,
    shifts=((0, 0), (1, 0), (0, 1), (1, 1)),
    expected_phases_per_position={"R": 1, "G1": 1, "G2": 1, "B": 1},
)

# 16-shot 2x super-resolution protocol: shifts in fine_grid_pixel units (p_fine = 2*p_ref + shift)
GFX100_16SHOT_SYNTHETIC_V1 = CameraProtocol(
    protocol_id="gfx100_16shot_synthetic_v1",
    status="synthetic_reference",
    coordinate_order="x_y",
    mapping="sample_to_reference",
    units="fine_grid_pixel",
    output_scale=2,
    shifts=tuple((dx, dy) for dy in range(4) for dx in range(4)),
    expected_phases_per_position={"R": 1, "G1": 1, "G2": 1, "B": 1},
)
