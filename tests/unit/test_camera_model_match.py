"""RAW EXIF identity against the DCP UniqueCameraModel of a calibration."""

import pytest

from scientific_raw.calibration.compatibility import _match_camera_model


@pytest.mark.parametrize(
    "make, model, unique",
    [
        ("NIKON CORPORATION", "NIKON D90", "Nikon D90"),
        ("NIKON CORPORATION", "NIKON D610", "Nikon D610"),
        ("SONY", "ILCE-7M3", "Sony ILCE-7M3"),
        ("Canon", "Canon EOS R5", "Canon EOS R5"),
        ("NIKON CORPORATION", "NIKON D90", "NIKON CORPORATION NIKON D90"),
    ],
)
def test_both_spellings_of_the_same_camera_match(make, model, unique):
    assert _match_camera_model(make, model, unique) is not None


@pytest.mark.parametrize("unique", ["Nikon D7000", "Nikon D900", "Canon D90", "D90"])
def test_another_camera_does_not_match(unique):
    assert _match_camera_model("NIKON CORPORATION", "NIKON D90", unique) is None
