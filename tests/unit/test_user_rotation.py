"""Quarter turns of the user: session, window, export, recipe, batch and CLI (synthetic data)."""

from __future__ import annotations

import os
from pathlib import Path

import numpy as np
import pytest
import tifffile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication
from test_detail_service import dcp, write_dng  # noqa: F401  (fixture and DNG writer)

from scientific_raw.batch import runner
from scientific_raw.batch.runner import _StrictRecipeParams, audit_batch, run_batch
from scientific_raw.batch.schemas import BatchJobSpec
from scientific_raw.cli.main import main
from scientific_raw.core.framing import Framing
from scientific_raw.detail.service import request_from_state
from scientific_raw.gui.main_window import ScientificRawMainWindow
from scientific_raw.mcp.controller import ScientificRawAgentController
from scientific_raw.mcp.exceptions import ScientificRawMcpError
from scientific_raw.workflows.pipeline import inspect_raw_service

SIZE = (64, 96)  # as write_dng takes it


@pytest.fixture(scope="module")
def app() -> QApplication:
    return QApplication.instance() or QApplication([])


def _session(monkeypatch, raw: Path, profile: Path) -> ScientificRawAgentController:
    monkeypatch.setattr(ScientificRawAgentController, "render_preview", lambda self, *a, **k: {})
    controller = ScientificRawAgentController()
    controller.load_raw_file(str(raw), render_preview=False)
    controller.load_dcp_profile(str(profile))
    controller.update_parameters(color_source="dcp", apply_hue_sat_map=False)
    return controller


def _export(controller: ScientificRawAgentController, path: Path) -> np.ndarray:
    controller.develop_and_export(output_path=str(path), save_report_json=False)
    return tifffile.imread(path)


def test_agent_cli_and_batch_export_the_same_turned_pixels(
    monkeypatch,
    tmp_path: Path,
    dcp: Path,  # noqa: F811 - pytest fixture
) -> None:
    in_dir = tmp_path / "in"
    in_dir.mkdir()
    raw = write_dng(in_dir / "a.dng", size=SIZE)
    controller = _session(monkeypatch, raw, dcp)
    plain = _export(controller, tmp_path / "plain.tif")

    with pytest.raises(ScientificRawMcpError):
        controller.update_parameters(rotate_quarter_turns=4)
    controller.update_parameters(rotate_quarter_turns=1)
    framing = controller.get_parameters()["data"]["parameters"]["rotate_quarter_turns"]
    assert framing == 1
    agent = _export(controller, tmp_path / "agent.tif")
    np.testing.assert_array_equal(agent, np.rot90(plain, -1))

    assert (
        main(
            [
                "develop",
                str(raw),
                "--output",
                str(tmp_path / "cli.tif"),
                "--profile",
                str(dcp),
                "--color-source",
                "dcp",
                "--wb",
                "camera",
                "--rotate",
                "90",
            ]
        )
        == 0
    )
    np.testing.assert_array_equal(tifffile.imread(tmp_path / "cli.tif"), agent)

    recipe = tmp_path / "turned.recipe"
    controller.save_develop_recipe(str(recipe))
    controller.update_parameters(rotate_quarter_turns=0)
    audit = controller.audit_develop_recipe(str(recipe))["data"]
    controller.load_develop_recipe(
        str(recipe),
        accepted_recipe_sha256=audit["recipe_sha256"],
        accept_deviations=True,
        accepted_capture_sha256=audit["capture"]["capture_sha256"],
        accepted_current_manifest_sha256=None,
    )
    assert controller.session.params.rotate_quarter_turns == 1

    out_dir = tmp_path / "out"
    done = run_batch(
        BatchJobSpec.model_validate(
            {
                "recipe_path": str(recipe),
                "input": {"directory": str(in_dir)},
                "output": {"directory": str(out_dir)},
                "policy": {"accept_capture_deviations": True},
            }
        )
    )
    assert done.counts["succeeded"] == 1
    (batch_output,) = out_dir.rglob("*.tif")
    np.testing.assert_array_equal(tifffile.imread(batch_output), agent)


def test_a_turn_leaves_the_detail_analysis_and_the_loupe_current(
    monkeypatch,
    tmp_path: Path,
    dcp: Path,  # noqa: F811 - pytest fixture
) -> None:
    controller = _session(monkeypatch, write_dng(tmp_path / "a.dng", size=SIZE), dcp)
    before = request_from_state(controller.session, stage="developed").fingerprint()
    controller.update_parameters(rotate_quarter_turns=1)
    assert request_from_state(controller.session, stage="developed").fingerprint() == before


def test_another_capture_starts_without_turns(
    monkeypatch,
    tmp_path: Path,
    dcp: Path,  # noqa: F811 - pytest fixture
) -> None:
    first = write_dng(tmp_path / "a.dng", size=SIZE)
    second = write_dng(tmp_path / "b.dng", size=SIZE, noise=0.01)
    controller = _session(monkeypatch, first, dcp)
    controller.update_parameters(rotate_quarter_turns=3)
    controller.load_raw_file(str(first), render_preview=False)
    assert controller.session.params.rotate_quarter_turns == 3  # the same capture
    controller.load_raw_file(str(second), render_preview=False)
    assert controller.session.params.rotate_quarter_turns == 0


def test_recipes_written_before_the_turns_have_none() -> None:
    from dataclasses import asdict

    from scientific_raw.gui.state import DevelopParameters

    session = asdict(DevelopParameters())
    del session["rotate_quarter_turns"]
    assert _StrictRecipeParams.model_validate(session).rotate_quarter_turns == 0


def test_buttons_turn_the_views_without_developing_anything_again(
    app: QApplication, tmp_path: Path
) -> None:
    window = ScientificRawMainWindow()
    try:
        section = window.framing_section
        assert not section.rotate_right.isEnabled()
        inspection = inspect_raw_service(write_dng(tmp_path / "a.dng", size=SIZE))
        window.state.inspection = inspection
        section.sync_from_state()
        window.preview_canvas.set_image(np.zeros((*SIZE, 3), np.uint8))
        width, height = window.preview_canvas.display_size()

        requested: list = []
        window.state.preview_requested.connect(lambda: requested.append(True))
        revisions = (window._hfp_revision, window.state.noise_revision)
        section.rotate_right.click()
        assert window.state.params.rotate_quarter_turns == 1
        assert window.preview_canvas.framing == window.detail_tab.canvas.framing == Framing(6)
        assert window.preview_canvas.display_size() == (height, width)
        assert "90" in section.turn_label.text()
        section.rotate_left.click()
        section.rotate_left.click()
        assert window.state.params.rotate_quarter_turns == 3

        # An agent turning the window goes the same way.
        window.state.params.rotate_quarter_turns = 2
        window.mcp_bridge._sync_gui_from_controller(
            "params_updated", {"changed": ["rotate_quarter_turns"]}
        )
        assert window.preview_canvas.framing == Framing(3)
        assert (window._hfp_revision, window.state.noise_revision) == revisions
        assert not requested
    finally:
        window.close()


def test_batch_audit_reports_captures_that_disagree_on_orientation(
    monkeypatch,
    tmp_path: Path,
    dcp: Path,  # noqa: F811 - pytest fixture
) -> None:
    in_dir = tmp_path / "in"
    in_dir.mkdir()
    raw = write_dng(in_dir / "a.dng", size=SIZE)
    write_dng(in_dir / "b.dng", size=SIZE, noise=0.01)
    controller = _session(monkeypatch, raw, dcp)
    recipe = tmp_path / "s.recipe"
    controller.save_develop_recipe(str(recipe))
    spec = BatchJobSpec.model_validate(
        {
            "recipe_path": str(recipe),
            "input": {"directory": str(in_dir)},
            "output": {"directory": str(tmp_path / "out")},
            "policy": {"accept_capture_deviations": True},
        }
    )
    assert not any("orientations" in w for w in audit_batch(spec).warnings)

    real = runner.inspect_raw_service

    def turned(path: Path):
        report = real(path)
        if path.name != "b.dng":
            return report
        geometry = report.geometry.model_copy(update={"orientation": 6})
        return report.model_copy(update={"geometry": geometry})

    monkeypatch.setattr(runner, "inspect_raw_service", turned)
    audit = audit_batch(spec)
    assert [i.capture_orientation for i in audit.items] == [0, 6]
    assert any("orientations" in w for w in audit.warnings)
