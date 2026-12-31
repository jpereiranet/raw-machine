"""RAW EXIF identity against the DCP UniqueCameraModel of a calibration."""

import pytest
from PIL import Image

from scientific_raw.calibration.compatibility import match_camera_model
from scientific_raw.decoders.capture_metadata import _cr3_model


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
    assert match_camera_model(make, model, unique) is not None


@pytest.mark.parametrize("unique", ["Nikon D7000", "Nikon D900", "Canon D90", "D90"])
def test_another_camera_does_not_match(unique):
    assert match_camera_model("NIKON CORPORATION", "NIKON D90", unique) is None


@pytest.mark.parametrize("model, exif", [("EOS R5 Mark II", "Canon EOS R5m2"), ("A", "B 2")])
def test_the_exif_name_matches_when_libraw_renames_the_model(model, exif):
    assert match_camera_model("Canon", model, exif) is None
    assert match_camera_model("Canon", model, exif, exif) == "CAMERA_MODEL_EXIF_NAME_MATCH"


def test_the_exif_name_does_not_reach_another_camera():
    assert match_camera_model("Canon", "EOS R5 Mark II", "Canon EOS R5", "Canon EOS R5m2") is None


def _box(kind, payload):
    return (8 + len(payload)).to_bytes(4, "big") + kind + payload


def test_cr3_model_is_read_from_the_cmt1_box(tmp_path):
    exif = Image.Exif()
    exif[0x0110] = "Canon EOS R5m2"
    tiff = exif.tobytes().removeprefix(b"Exif\x00\x00")
    canon = bytes.fromhex("85c0b687820f11e08111f4ce462b6a48")
    moov = _box(b"moov", _box(b"uuid", canon + _box(b"CNCV", b"x") + _box(b"CMT1", tiff)))
    path = tmp_path / "a.cr3"
    path.write_bytes(_box(b"ftyp", b"crx ") + moov)
    assert _cr3_model(path) == "Canon EOS R5m2"
    path.write_bytes(_box(b"ftyp", b"heic") + moov)
    assert _cr3_model(path) is None
    path.write_bytes((_box(b"ftyp", b"crx ") + moov)[:40])
    assert _cr3_model(path) is None
