"""Framing: capture orientation on screen and in the development (synthetic data only)."""

from __future__ import annotations

import numpy as np
import pytest

from scientific_raw.core.buffers import ImageBuffer, MaskSet
from scientific_raw.core.domains import Domain, Layout, WhiteBalanceState
from scientific_raw.core.errors import ScientificRawError
from scientific_raw.core.framing import Framing, capture_framing
from scientific_raw.core.metadata import Geometry, ProcessingContext, SignalDescriptor
from scientific_raw.export.framing import FramingOperator

WIDTH, HEIGHT = 7, 4
IMAGE = np.arange(WIDTH * HEIGHT, dtype=np.float32).reshape(HEIGHT, WIDTH)


def test_libraw_codes_turn_as_documented() -> None:
    assert np.array_equal(Framing(6).apply(IMAGE), np.rot90(IMAGE, -1))  # clockwise
    assert np.array_equal(Framing(5).apply(IMAGE), np.rot90(IMAGE, 1))
    assert np.array_equal(Framing(3).apply(IMAGE), np.rot90(IMAGE, 2))
    assert Framing(0).apply(IMAGE) is IMAGE


@pytest.mark.parametrize("orientation", range(8))
def test_coordinates_follow_the_pixels(orientation: int) -> None:
    framing = Framing(orientation)
    out = framing.apply(IMAGE)
    assert framing.output_size(WIDTH, HEIGHT) == (out.shape[1], out.shape[0])
    for row, column in ((0, 0), (1, 5), (3, 6)):
        centre = [(column + 0.5, row + 0.5)]
        x, y = framing.to_output(centre, WIDTH, HEIGHT)[0]
        assert out[int(y), int(x)] == IMAGE[row, column]
        np.testing.assert_allclose(framing.to_sensor([(x, y)], WIDTH, HEIGHT), centre)


@pytest.mark.parametrize("orientation", range(8))
def test_rectangle_placed_on_screen_looks_upright(orientation: int) -> None:
    """The angle and corner order used for chart ROIs: local x to the right, y downwards."""
    framing = Framing(orientation)
    shown = np.array([(1.0, 1.0), (3.0, 1.0), (3.0, 2.0), (1.0, 2.0)])
    sensor = framing.to_sensor(shown, WIDTH, HEIGHT)
    np.testing.assert_allclose(framing.order_quad(sensor[[2, 0, 3, 1]], WIDTH, HEIGHT), sensor)
    top_left, top_right, _, bottom_left = framing.rectangle_corners(sensor)
    angle = np.radians(framing.sensor_angle())
    np.testing.assert_allclose(
        (top_right - top_left) / 2, (np.cos(angle), np.sin(angle)), atol=1e-12
    )
    np.testing.assert_allclose(bottom_left - top_left, (-np.sin(angle), np.cos(angle)), atol=1e-12)


@pytest.mark.parametrize("orientation", range(8))
@pytest.mark.parametrize("quarter_turns", range(4))
def test_user_turns_are_added_clockwise_to_the_capture(
    orientation: int, quarter_turns: int
) -> None:
    capture = Framing(orientation)
    turned = capture.turned(quarter_turns)
    np.testing.assert_array_equal(
        turned.apply(IMAGE), np.rot90(capture.apply(IMAGE), -quarter_turns)
    )
    assert turned.mirrored == capture.mirrored
    assert turned.turned((4 - quarter_turns) % 4) == capture


def test_only_whole_quarter_turns_are_accepted() -> None:
    for wrong in (-1, 4, 1.0, True):
        with pytest.raises(ValueError):
            Framing().turned(wrong)  # type: ignore[arg-type]


def test_unknown_or_missing_orientation_leaves_the_sensor_image() -> None:
    assert capture_framing(None).is_identity
    assert Framing.from_capture(None).is_identity
    assert Framing.from_capture(90).is_identity
    with pytest.raises(ValueError):
        Framing(8)


def test_operator_turns_data_and_masks_without_touching_values() -> None:
    data = np.repeat(IMAGE[..., None], 3, axis=2)
    mask = IMAGE > 20
    buffer = ImageBuffer(
        data=data,
        descriptor=SignalDescriptor(
            domain=Domain.XYZ_D50,
            layout=Layout.XYZ,
            channels=("X", "Y", "Z"),
            unit="relative",
            encoding="linear",
            white_balance_state=WhiteBalanceState.CAMERA_NEUTRAL_APPLIED,
            geometry=Geometry(visible_size=(WIDTH, HEIGHT), orientation=6),
            dtype="float32",
        ),
        masks=MaskSet(invalid=mask),
    )
    context = ProcessingContext(mode="strict", reference_dtype="float32")
    result = FramingOperator().execute(buffer, {"orientation": 6}, context)
    out = result.buffer
    assert np.array_equal(out.data[..., 0], np.rot90(IMAGE, -1))
    assert np.array_equal(out.masks.invalid, np.rot90(mask, -1))
    assert out.data.flags["C_CONTIGUOUS"] and not np.shares_memory(out.data, data)
    assert out.descriptor.geometry.visible_size == (HEIGHT, WIDTH)
    assert out.descriptor.geometry.orientation == 0
    with pytest.raises(ScientificRawError):
        FramingOperator().execute(buffer, {"orientation": 6, "crop": [0.6, 0, 0.5, 0.5]}, context)
