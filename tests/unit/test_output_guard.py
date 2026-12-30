"""An export must never replace the RAW capture or another input of the development."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from scientific_raw.cli.main import main
from scientific_raw.core.errors import ErrorCode, ScientificRawError
from scientific_raw.core.output_guard import ensure_outputs_preserve_sources
from scientific_raw.mcp.controller import ScientificRawAgentController
from scientific_raw.mcp.exceptions import ScientificRawMcpError
from scientific_raw.workflows.pipeline import develop_raw_service

_ORIGINAL = b"ORIGINAL RAW BYTES"


@pytest.fixture
def raw(tmp_path: Path) -> Path:
    path = tmp_path / "capture.dng"
    path.write_bytes(_ORIGINAL)
    return path


def test_distinct_outputs_are_accepted(raw: Path, tmp_path: Path) -> None:
    ensure_outputs_preserve_sources(
        (tmp_path / "out.tif", None, tmp_path / "out.report.json"), (raw, None)
    )


@pytest.mark.parametrize("name", ["capture.dng", "other.NEF", "new.raf"])
def test_raw_extensions_are_never_written(raw: Path, tmp_path: Path, name: str) -> None:
    with pytest.raises(ScientificRawError) as info:
        ensure_outputs_preserve_sources((tmp_path / name,), ())
    assert info.value.code == ErrorCode.INVALID_PARAMETER


def test_hard_link_to_a_source_is_rejected(raw: Path, tmp_path: Path) -> None:
    link = tmp_path / "alias.tif"
    os.link(raw, link)
    with pytest.raises(ScientificRawError, match="input of this development"):
        ensure_outputs_preserve_sources((link,), (raw,))


def test_two_outputs_cannot_share_a_path(tmp_path: Path) -> None:
    with pytest.raises(ScientificRawError, match="two different outputs"):
        ensure_outputs_preserve_sources((tmp_path / "a.tif", tmp_path / "." / "a.tif"), ())


@pytest.mark.parametrize("key", ["manifest_path", "profile_path"])
def test_pipeline_keeps_calibration_files(raw: Path, tmp_path: Path, key: str) -> None:
    source = tmp_path / ("camera.cal" if key == "manifest_path" else "camera.dcp")
    source.write_bytes(b"CALIBRATION")
    with pytest.raises(ScientificRawError, match="input of this development"):
        develop_raw_service(raw, output_path=source, **{key: source})
    assert source.read_bytes() == b"CALIBRATION"


def test_pipeline_refuses_to_overwrite_the_raw(raw: Path, tmp_path: Path) -> None:
    with pytest.raises(ScientificRawError) as info:
        develop_raw_service(raw, output_path=raw)
    assert info.value.code == ErrorCode.INVALID_PARAMETER
    with pytest.raises(ScientificRawError):
        develop_raw_service(
            raw,
            output_path=tmp_path / "ok.tif",
            proxy_options={"enabled": True, "output_path": str(raw)},
        )
    assert raw.read_bytes() == _ORIGINAL


@pytest.mark.parametrize("extra", [[], ["--report"]])
def test_cli_develop_refuses_to_overwrite_the_raw(
    raw: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str], extra: list[str]
) -> None:
    output = str(tmp_path / "out.tif") if extra else str(raw)
    argv = ["develop", str(raw), "--output", output, *extra, *([str(raw)] if extra else [])]
    assert main(argv) == 2
    assert "INVALID_PARAMETER" in capsys.readouterr().err
    assert raw.read_bytes() == _ORIGINAL


@pytest.mark.parametrize("field", ["output_path", "report_path"])
def test_mcp_export_refuses_to_overwrite_the_raw(raw: Path, tmp_path: Path, field: str) -> None:
    controller = ScientificRawAgentController()
    controller.session.raw_path = raw
    arguments = {"output_path": str(tmp_path / "out.tif"), field: str(raw)}
    with pytest.raises(ScientificRawMcpError, match="Output"):
        controller.develop_and_export(**arguments)
    assert raw.read_bytes() == _ORIGINAL
