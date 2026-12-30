"""Sidecar, export notice, RAW file filter and Bayer pattern (audit items B4 to B7)."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from scientific_raw.cli.main import main
from scientific_raw.core import ErrorCode, ScientificRawError
from scientific_raw.decoders import RawPyDecoder
from scientific_raw.gui.preview_service import PreviewService
from scientific_raw.workflows.pipeline import develop_raw_service


@pytest.mark.parametrize("report_name", [None, "reports/other.json"])
def test_cli_develop_writes_the_sidecar(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, report_name: str | None
) -> None:
    class Report:
        artifacts = {"master": {"relative_path": "shot.tif"}}

        def model_copy(self, *, update: dict) -> "Report":
            copy = Report()
            copy.artifacts = update["artifacts"]
            return copy

        def model_dump(self, mode: str = "python") -> dict:
            return {"artifacts": self.artifacts}

        def model_dump_json(self, indent: int | None = None) -> str:
            return json.dumps(self.model_dump())

    # ``scientific_raw.cli.main`` as an attribute is the function, not the module.
    monkeypatch.setattr(sys.modules["scientific_raw.cli.main"], "develop_raw_service",
                        lambda *args, **kwargs: (None, Report(), None))
    argv = ["develop", str(tmp_path / "shot.dng"), "--output", str(tmp_path / "shot.tif")]
    sidecar = tmp_path / (report_name or "shot.report.json")
    sidecar.parent.mkdir(exist_ok=True)
    assert main(argv + (["--report", str(sidecar)] if report_name else [])) == 0
    written = json.loads(sidecar.read_text(encoding="utf-8"))
    expected = "../shot.tif" if report_name else "shot.tif"
    assert written["artifacts"]["master"]["relative_path"] == expected


@pytest.mark.parametrize("use", ["develop", "preview"])
def test_a_raw_without_bayer_pattern_is_not_taken_as_rggb(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, use: str
) -> None:
    raw = tmp_path / "frame.raf"
    raw.write_bytes(b"x")
    inspection = SimpleNamespace(cfa_pattern_visible=None, cfa_pattern_string="RGGB",
                                 layout=SimpleNamespace(value="xtrans"))
    monkeypatch.setattr(RawPyDecoder, "inspect", lambda self, path: inspection)
    monkeypatch.setattr(RawPyDecoder, "decode",
                        lambda self, *args, **kwargs: pytest.fail("decoded without a Bayer phase"))
    with pytest.raises(ScientificRawError) as info:
        if use == "preview":
            PreviewService()._load_frame(raw)
        else:
            develop_raw_service(raw, output_path=tmp_path / "out.tif", inspection=inspection)
    assert info.value.code == ErrorCode.UNSUPPORTED_INPUT


def test_gui_file_filter_lists_every_batch_extension(monkeypatch: pytest.MonkeyPatch) -> None:
    from PySide6.QtWidgets import QApplication, QFileDialog

    from scientific_raw.batch.schemas import DEFAULT_RAW_EXTENSIONS
    from scientific_raw.gui.sections.input_calibration import InputCalibrationSection

    app = QApplication.instance() or QApplication([])
    assert app is not None
    filters = []
    monkeypatch.setattr(QFileDialog, "getOpenFileName",
                        lambda *args, **kwargs: filters.append(args[3]) or ("", ""))
    InputCalibrationSection._browse_raw(None)  # type: ignore[arg-type]
    listed = filters[0].split("(")[1].split(")")[0].split()
    assert listed == [f"*{extension}" for extension in DEFAULT_RAW_EXTENSIONS]
