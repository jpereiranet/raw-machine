"""Exposure formatting is display-only and tolerates decoder float noise."""

import pytest

from scientific_raw.gui.sections.input_calibration import _format_exposure_time


@pytest.mark.parametrize(
    ("seconds", "expected"),
    [
        (0.00800000038, "1/125s"),
        (1 / 30, "1/30s"),
        (1 / 250, "1/250s"),
        (1.0, "1s"),
        (2.5, "2.5s"),
        (0.4, "0.4s"),
        (None, "unknown"),
        (0.0, "unknown"),
        (float("nan"), "unknown"),
    ],
)
def test_exposure_display(seconds: float | None, expected: str) -> None:
    assert _format_exposure_time(seconds) == expected
