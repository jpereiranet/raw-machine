"""Detail analysis of synthetic DNG files through the real decoder and pipeline."""

from __future__ import annotations

import base64
import json
import time
from pathlib import Path

import numpy as np
import pytest
import tifffile
from scipy.ndimage import gaussian_filter

from scientific_raw.core.errors import ScientificRawError
from scientific_raw.detail.engine import DetailState
from scientific_raw.detail.service import DetailRequest, run_detail_analysis
from scientific_raw.scratch import ScratchSession

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "manifests" / "calibration_raw.json"


def write_dng(
    path: Path, *, size: tuple[int, int] = (384, 512), blur: float = 0.0, noise: float = 0.0
) -> Path:
    """A 14-bit RGGB DNG of a random texture, optionally blurred and noisy."""
    rng = np.random.default_rng(11)
    scene = 0.3 + 0.25 * (gaussian_filter(rng.random(size), 1.0) - 0.5) * 3
    if blur:
        scene = gaussian_filter(scene, blur)
    scene = scene + rng.normal(0, noise, size) if noise else scene
    data = np.clip(np.rint(512 + scene * (16383 - 512)), 0, 16383).astype(np.uint16)
    matrix = (1, 1, 0, 1, 0, 1, 0, 1, 1, 1, 0, 1, 0, 1, 0, 1, 1, 1)
    tags = [
        (50706, "B", 4, (1, 4, 0, 0), True),  # DNGVersion
        (50708, "s", 0, "Synthetic Detail", True),  # UniqueCameraModel
        (271, "s", 0, "Synthetic", True),
        (272, "s", 0, "Detail", True),
        (33421, "H", 2, (2, 2), True),  # CFARepeatPatternDim
        (33422, "B", 4, (0, 1, 1, 2), True),  # CFAPattern RGGB
        (50714, "H", 1, 512, True),  # BlackLevel
        (50717, "I", 1, 16383, True),  # WhiteLevel
        (50721, "2i", 9, matrix, True),  # ColorMatrix1
        (50728, "2I", 3, (1, 2, 1, 1, 2, 3), True),  # AsShotNeutral
        (50778, "H", 1, 21, True),  # CalibrationIlluminant1
    ]
    tifffile.imwrite(path, data, photometric=32803, extratags=tags, subfiletype=0)
    return path


@pytest.fixture
def dcp(tmp_path: Path) -> Path:
    manifest = json.loads(FIXTURE.read_text(encoding="utf-8"))

    def find(node: object) -> str | None:
        if isinstance(node, dict):
            if "embedded_dcp_base64" in node:
                return node["embedded_dcp_base64"]
            node = list(node.values())
        if isinstance(node, list):
            for item in node:
                found = find(item)
                if found:
                    return found
        return None

    path = tmp_path / "profile.dcp"
    path.write_bytes(base64.b64decode(find(manifest)))
    return path


def test_capture_stage_reads_a_dng(tmp_path: Path) -> None:
    sharp = run_detail_analysis(
        DetailRequest(raw_path=write_dng(tmp_path / "sharp.dng"), noise_source="MANIFEST")
    )
    soft = run_detail_analysis(
        DetailRequest(raw_path=write_dng(tmp_path / "soft.dng", blur=2.0), noise_source="MANIFEST")
    )
    provenance = sharp.result.provenance
    assert provenance["channel"] == "camera_green"
    assert provenance["demosaicing"] == "reconstruction.malvar2004"
    assert provenance["noise"]["status"] == "unknown"
    assert any(w.startswith("NOISE_UNKNOWN") for w in sharp.result.warnings)
    assert sharp.result.image_shape == (384, 512)
    assert sharp.preview.shape == (384, 512) and sharp.preview_scale == 1
    fine = [a.result.summary()["fine_band_energy"]["median"] for a in (sharp, soft)]
    assert fine[0] > 10 * fine[1]


def _manual_model(sigma: float) -> dict:
    return {
        "model_type": "gaussian_constant",
        "channels": {
            p: {"variance": sigma**2, "usable_range": [0.0, 1.0]} for p in ("R", "G1", "G2", "B")
        },
    }


@pytest.mark.parametrize(
    "demosaicing,status", [("malvar2004", "modelled"), ("menon2007", "approximate")]
)
def test_capture_noise_floor_uses_the_noise_model(
    tmp_path: Path, demosaicing: str, status: str
) -> None:
    pytest.importorskip("sensor_noise_core")
    flat = tmp_path / "noise.dng"
    rng = np.random.default_rng(12)
    data = np.rint(512 + (0.3 + rng.normal(0, 0.004, (384, 512))) * (16383 - 512))
    write_dng(flat)
    with tifffile.TiffFile(flat) as tif:
        offset = tif.pages[0].dataoffsets[0]
    with flat.open("r+b") as stream:
        stream.seek(offset)
        stream.write(data.astype("<u2").tobytes())
    analysis = run_detail_analysis(
        DetailRequest(
            raw_path=flat,
            demosaicing=demosaicing,
            noise_source="MANUAL",
            noise_manual_model=_manual_model(0.004),
        )
    )
    assert analysis.result.provenance["noise"]["status"] == status
    assert analysis.result.provenance["noise"]["source"] == "user_supplied"
    states = analysis.result.state
    assert np.mean(states == DetailState.BELOW_NOISE_FLOOR) > 0.9


def test_developed_stage_runs_the_pipeline(
    tmp_path: Path, dcp: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from scientific_raw import scratch

    (tmp_path / "scratch").mkdir()
    monkeypatch.setattr(scratch, "configured_directory", lambda: tmp_path / "scratch")
    raw = write_dng(tmp_path / "developed.dng")
    options = {"profile_path": dcp, "color_source": "dcp", "mode": "standard", "wb_mode": "camera"}
    analysis = run_detail_analysis(
        DetailRequest(raw_path=raw, stage="developed", develop_options=options),
        scratch=ScratchSession(),
    )
    provenance = analysis.result.provenance
    assert provenance["channel"] == "xyz_d50_y" and provenance["profile_sha256"]
    assert analysis.result.summary()["valid_windows"] > 0
    assert analysis.result.image_shape == (384, 512)


def test_request_errors_and_fingerprint(tmp_path: Path) -> None:
    raw = write_dng(tmp_path / "errors.dng")
    with pytest.raises(ScientificRawError):
        run_detail_analysis(DetailRequest(raw_path=raw, demosaicing="superpixel"))
    with pytest.raises(ScientificRawError):
        run_detail_analysis(DetailRequest(raw_path=raw, stage="other"))
    with pytest.raises(ScientificRawError):
        run_detail_analysis(DetailRequest(raw_path=raw, capture_sha256="0" * 64))
    with pytest.raises(InterruptedError):
        run_detail_analysis(DetailRequest(raw_path=raw), cancelled=lambda: True)
    base = DetailRequest(raw_path=raw)
    other_stage_only = DetailRequest(raw_path=raw, develop_options={"exposure_ev": 1.0})
    assert base.fingerprint() == other_stage_only.fingerprint()
    assert base.fingerprint() != DetailRequest(raw_path=raw, demosaicing="bilinear").fingerprint()
    assert base.fingerprint() != DetailRequest(raw_path=raw, window=64).fingerprint()


def test_cli_writes_report_maps_and_picture(tmp_path: Path, capsys: pytest.CaptureFixture) -> None:
    from scientific_raw.cli.main import main

    raw = write_dng(tmp_path / "cli.dng")
    output = tmp_path / "cli_detail.json"
    arguments = [
        "detail",
        str(raw),
        "--output",
        str(output),
        "--window",
        "64",
        "--noise-source",
        "MANIFEST",
    ]
    assert main(arguments) == 0
    document = json.loads(capsys.readouterr().out)
    assert document["analysis"]["window_px"] == 64
    assert all(Path(p).is_file() for p in document["files"].values())
    assert main(arguments) == 2  # no silent overwrite
    assert main([*arguments, "--overwrite"]) == 0
    assert main(["detail", str(raw), "--stage", "developed"]) == 2  # no profile


def _wait(controller: object) -> dict:
    for _ in range(600):
        data = controller.get_detail_analysis()["data"]  # type: ignore[attr-defined]
        active = controller.session.tasks.snapshot()["active"]  # type: ignore[attr-defined]
        if data["status"] != "running" and active is None:
            return data
        time.sleep(0.05)
    raise AssertionError("detail analysis did not finish")


def test_headless_mcp_tools(tmp_path: Path) -> None:
    from scientific_raw.mcp.controller import ScientificRawAgentController
    from scientific_raw.mcp.exceptions import ScientificRawMcpError
    from scientific_raw.mcp.server import build_default_registry

    controller = ScientificRawAgentController()
    with pytest.raises(ScientificRawMcpError):
        controller.analyze_detail()
    assert controller.get_detail_analysis()["data"]["status"] == "unavailable"
    controller.load_raw_file(str(write_dng(tmp_path / "mcp.dng")), render_preview=False)
    controller.analyze_detail(window=64)
    data = _wait(controller)
    assert data["status"] == "completed", data["error"]
    assert data["report"]["summary"]["valid_windows"] > 0
    json.dumps(data, allow_nan=False)
    detailed = controller.get_detail_analysis(window_row=1, window_column=2, map_name="hfer")
    assert detailed["data"]["window"]["state"] == "VALID"
    rows, columns = detailed["data"]["map"]["rows_columns"]
    assert len(detailed["data"]["map"]["values"]) == rows
    assert len(detailed["data"]["map"]["values"][0]) == columns

    target = str(tmp_path / "mcp_detail.json")
    files = controller.export_detail_analysis(output_path=target)["data"]["files"]
    assert set(files) == {"json", "npz", "png"}
    with pytest.raises(ScientificRawMcpError):
        controller.export_detail_analysis(output_path=target)

    controller.session.params.exposure_ev = 1.0  # not used by the capture stage
    assert controller.get_detail_analysis()["data"]["status"] == "completed"
    controller.session.params.demosaicing = "bilinear"
    assert controller.get_detail_analysis()["data"]["status"] == "stale"
    assert controller.cancel_detail_analysis()["data"]["cancelled"] is False

    controller.load_raw_file(str(write_dng(tmp_path / "other.dng")), render_preview=False)
    assert controller.get_detail_analysis()["data"]["status"] == "unavailable"

    names = {tool["name"] for tool in build_default_registry(controller).list_tools()}
    assert {
        "analyze_detail",
        "get_detail_analysis",
        "cancel_detail_analysis",
        "export_detail_analysis",
    } <= names


def test_gui_tab_follows_the_session(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    from scientific_raw.decoders import RawPyDecoder
    from scientific_raw.gui.main_window import ScientificRawMainWindow

    app = QApplication.instance() or QApplication([])
    window = ScientificRawMainWindow()
    controller = window.mcp_bridge.controller

    def pump(until) -> None:  # type: ignore[no-untyped-def]
        for _ in range(1500):
            app.processEvents()
            if until():
                return
            time.sleep(0.02)
        raise AssertionError("timed out")

    try:
        raw = write_dng(tmp_path / "gui.dng")
        window.state.set_raw_inspection(raw, RawPyDecoder().inspect(raw))
        pump(lambda: window.state.tasks.snapshot()["active"] is None)
        assert (
            window.preview_tabs.indexOf(window.detail_tab)
            == window.preview_tabs.indexOf(window.noise_tab) + 1
        )
        controller.analyze_detail()
        pump(lambda: window.state.detail_status != "running")
        tab = window.detail_tab
        assert window.state.detail_status == "completed", window.state.detail_error
        assert tab.export_btn.isEnabled() and not tab.cancel_btn.isEnabled()
        assert "%" in tab.cards[2].value_label.text()
        tab._show_window((1, 1))
        assert "px" in tab.window_label.text()
        window.preview_tabs.setCurrentWidget(tab)
        for width in (1300, 1700):
            window.resize(width, 900)
            window.show()
            for _ in range(20):
                app.processEvents()
            left, right = tab.columns
            assert abs(left.width() - right.width()) <= 1, (width, left.width(), right.width())
        tab.select(map_name="state")
        legend = tab.legend_label.text()
        assert "%" in legend and "not how much detail" in legend
        noisy = tab.analysis.result.noise_energy is None
        assert ("Noise floor unknown" in legend) == noisy
        tab.select(map_name="hfer")
        assert tab.limits() is None
        tab.scale_combo.setCurrentIndex(1)
        assert tab.limits() == (0.0, 100.0)
        controller.select_gui_tab(preview_tab="detail")
        assert window.preview_tabs.currentWidget() is tab
        window.state.params.demosaicing = "bilinear"
        window.state.notify_params_changed(refresh_preview=False)
        assert window.state.detail_status == "stale"
        other = write_dng(tmp_path / "gui_other.dng")
        window.state.set_raw_inspection(other, RawPyDecoder().inspect(other))
        assert window.state.detail_status == "unavailable" and tab.analysis is None
    finally:
        window.close()
