"""Every exported image carries its capture metadata and RAW identity in a sidecar."""

from __future__ import annotations

import io
import json
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image
from test_detail_service import write_dng

from scientific_raw.decoders.capture_metadata import read_capture_metadata
from scientific_raw.export.jpeg import _build_basic_exif
from scientific_raw.mcp.controller import ScientificRawAgentController
from scientific_raw.provenance.hashing import sha256_file


class _Tag:
    def __init__(self, value: object) -> None:
        self.value = value


def _fake_tiff(monkeypatch: pytest.MonkeyPatch, exif: dict) -> None:
    class Tiff:
        def __init__(self, _path: Path) -> None:
            self.pages = [SimpleNamespace(tags={"Make": _Tag("Maker"), "ExifTag": _Tag(exif)})]

        def __enter__(self) -> Tiff:
            return self

        def __exit__(self, *args: object) -> None:
            pass

    monkeypatch.setattr("tifffile.TiffFile", Tiff)


def _raw(**other: object) -> SimpleNamespace:
    return SimpleNamespace(other=SimpleNamespace(**other))


def test_offset_and_decimals_give_local_and_utc_times(monkeypatch: pytest.MonkeyPatch) -> None:
    _fake_tiff(
        monkeypatch,
        {
            "DateTimeOriginal": "2026:05:04 10:11:12",
            "OffsetTimeOriginal": "+02:00",
            "SubsecTimeOriginal": "057",
        },
    )
    capture, sources, _ = read_capture_metadata(Path("a.nef"), _raw(timestamp=None))
    assert capture.timestamp_local == "2026-05-04T10:11:12.057"
    assert capture.utc_offset == "+02:00"
    assert capture.timestamp_utc == "2026-05-04T08:11:12.057+00:00"
    assert sources["timestamp_utc"] == "tiff_exif"


def test_local_time_without_offset_is_never_called_utc(monkeypatch: pytest.MonkeyPatch) -> None:
    _fake_tiff(monkeypatch, {"DateTimeOriginal": "2026:05:04 10:11:12"})
    capture, sources, _ = read_capture_metadata(Path("a.nef"), _raw(timestamp=None))
    assert capture.timestamp_local == "2026-05-04T10:11:12"
    assert capture.timestamp_utc is None and capture.utc_offset is None
    assert sources["timestamp_utc"] == "unknown"


def test_libraw_datetime_and_lens_are_used_and_the_epoch_is_not() -> None:
    raw = _raw(timestamp=datetime(2026, 5, 4, 10, 11, 12))
    raw.lens = SimpleNamespace(model="GF110mmF5.6")
    capture, sources, _ = read_capture_metadata(Path("missing.raf"), raw)
    assert capture.timestamp_local == "2026-05-04T10:11:12" and capture.timestamp_utc is None
    assert capture.lens_model == "GF110mmF5.6"
    assert sources["timestamp_local"] == sources["lens_model"] == "rawpy_libraw"
    epoch = _raw(timestamp=datetime(1970, 1, 1, 1))
    empty, _, _ = read_capture_metadata(Path("missing.raf"), epoch)
    assert empty.timestamp_local is None


def test_non_tiff_container_reads_the_exif_of_the_preview() -> None:
    exif = Image.Exif()
    exif[271], exif[272] = "FUJIFILM", "GFX100S"
    sub = exif.get_ifd(0x8769)
    sub[36867], sub[36881], sub[37521] = "2026:05:04 10:11:12", "+02:00", "45"
    stream = io.BytesIO()
    Image.new("RGB", (8, 8)).save(stream, "JPEG", exif=exif.tobytes())
    raw = _raw(timestamp=None)
    raw.extract_thumb = lambda: SimpleNamespace(
        format=SimpleNamespace(name="JPEG"), data=stream.getvalue()
    )
    capture, sources, device = read_capture_metadata(Path("missing.raf"), raw)
    assert device == {"camera_make": "FUJIFILM", "camera_model": "GFX100S"}
    assert capture.timestamp_utc == "2026-05-04T08:11:12.450+00:00"
    assert sources["camera_model"] == sources["timestamp_local"] == "embedded_jpeg_exif"


def test_proxy_exif_keeps_the_camera_clock_offset_and_decimals() -> None:
    exif = _build_basic_exif(
        {
            "timestamp_local": "2026-05-04T10:11:12.057",
            "utc_offset": "+02:00",
            "timestamp_utc": "2026-05-04T08:11:12.057+00:00",
        }
    )
    assert exif is not None
    sub = exif.get_ifd(0x8769)
    assert (sub[36867], sub[36881], sub[37521]) == ("2026:05:04 10:11:12", "+02:00", "057")


def test_headless_export_always_writes_the_sidecar(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(ScientificRawAgentController, "render_preview", lambda self, *a, **k: {})
    raw = write_dng(tmp_path / "shot.dng", size=(64, 96))
    controller = ScientificRawAgentController()
    controller.load_raw_file(str(raw), render_preview=False)
    controller.update_parameters(mode="standard", export_report_json=False)

    output = tmp_path / "shot.tif"
    controller.develop_and_export(output_path=str(output))
    sidecar = json.loads((tmp_path / "shot.report.json").read_text(encoding="utf-8"))
    assert sidecar["source_raw"] == {"file_name": "shot.dng", "sha256": sha256_file(raw)}
    assert sidecar["capture"]["camera_model"] == "Detail"
    assert {
        "iso",
        "exposure_time_s",
        "aperture_f_number",
        "timestamp_local",
        "utc_offset",
        "timestamp_utc",
    } <= set(sidecar["capture"])
    assert sidecar["artifacts"]["master"]["relative_path"] == "shot.tif"
    assert sidecar["radiometry"] is not None

    elsewhere = tmp_path / "reports" / "other.json"
    elsewhere.parent.mkdir()
    controller.develop_and_export(output_path=str(output), report_path=str(elsewhere))
    moved = json.loads(elsewhere.read_text(encoding="utf-8"))
    assert moved["artifacts"]["master"]["relative_path"] == "../shot.tif"
