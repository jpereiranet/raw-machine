import numpy as np
import pytest

from scientific_raw.color import D50_WHITE_XYZ
from scientific_raw.measurement.plot_data import (
    graph_data,
    predict_tone_delta_e_impact,
    reference_lab_to_xyz,
    tone_calibration_plot_data,
    wb_calibration_plot_data,
)
from scientific_raw.measurement.reference_color import LabReference
from scientific_raw.measurement.tone_curve import build_tone_candidate
from scientific_raw.measurement.tonal import ExposureDiagnostic
from scientific_raw.measurement.white_balance import NeutralDiagnostic


def test_reference_colours_and_neutral_response_use_matching_ids():
    reference = LabReference({"sample-001": np.array([100., 0, 0]),
                              "sample-002": np.array([50., 50., 40.])}, D50_WHITE_XYZ, "synthetic")
    readings = [("sample-001", {}, {"delta_e": 2.0, "xyz_d50": D50_WHITE_XYZ.copy()}),
                ("sample-002", {}, {"delta_e": 3.0, "xyz_d50": D50_WHITE_XYZ * .3}),
                ("unmatched", {}, {"delta_e": None})]
    bars, points = graph_data(readings, reference, ("sample-001", "sample-002", "missing"))
    assert [b["id"] for b in bars] == ["sample-001", "sample-002"]
    assert all(250 <= c <= 255 for c in bars[0]["color"])
    assert bars[1]["color"][0] > bars[1]["color"][1]
    assert [p["id"] for p in points] == ["sample-002", "sample-001"]
    assert points[1]["reference_y"] == 1
    assert points[1]["measured_y"] == 1
    assert points[0]["reference_y"] == reference_lab_to_xyz(reference.labs["sample-002"], D50_WHITE_XYZ)[1]


def test_missing_reference_or_sequence_never_invents_points():
    assert graph_data([], None, ("sample-001",)) == ([], [])
    reference = LabReference({"sample-001": np.array([50., 0, 0])}, D50_WHITE_XYZ, "synthetic")
    bars, points = graph_data([("sample-001", {}, {"delta_e": 1., "xyz_d50": D50_WHITE_XYZ})], reference, ())
    assert len(bars) == 1 and not points


def test_wb_calibration_plot_data_computes_severity_gain_delta_and_predictions():
    reference = LabReference(
        {"sample-001": np.array([40.0, 0.0, 0.0]), "sample-002": np.array([80.0, 0.0, 0.0])},
        D50_WHITE_XYZ,
        "synthetic",
    )
    measurements = [
        ("sample-001", {}, {"lab": np.array([40.0, -0.15, 0.05])}),
        ("sample-002", {}, {"lab": np.array([80.0, -0.20, 0.02])}),
    ]
    cand = NeutralDiagnostic(
        neutral=(0.40, 1.0, 0.80),
        residual_ab=np.array([[0.01, -0.02], [-0.01, 0.01]]),
        count=2,
    )
    data = wb_calibration_plot_data(
        measurements,
        reference,
        ("sample-001", "sample-002"),
        used_ids=("sample-001", "sample-002"),
        initial_neutral=(0.44, 1.0, 0.72),
        candidate=cand,
    )
    assert data["severity"] == "negligible"
    assert data["rms_before"] < 0.5
    assert data["rms_after"] < data["rms_before"]
    rg_pct, bg_pct = data["gain_delta_pct"]
    assert rg_pct == pytest.approx((0.44 / 0.40 - 1.0) * 100.0)
    assert bg_pct == pytest.approx((0.72 / 0.80 - 1.0) * 100.0)


def test_tone_calibration_plot_data_distinguishes_negligible_exposure_and_nonlinear():
    points_ok = [
        {"id": "p1", "measured_y": 0.1, "reference_y": 0.1},
        {"id": "p2", "measured_y": 0.5, "reference_y": 0.5},
        {"id": "p3", "measured_y": 0.9, "reference_y": 0.9},
    ]
    fit_ok = ExposureDiagnostic(gain=1.0, rmse_before=0.0, rmse_after=0.0, count=3)
    curve_ok = build_tone_candidate([0.1, 0.5, 0.9], [0.1, 0.5, 0.9])
    res_ok = tone_calibration_plot_data(points_ok, fit_ok, curve=curve_ok)
    assert res_ok["severity"] == "negligible"
    assert res_ok["curve_y"] is not None

    points_ev = [
        {"id": "p1", "measured_y": 0.05, "reference_y": 0.1},
        {"id": "p2", "measured_y": 0.25, "reference_y": 0.5},
        {"id": "p3", "measured_y": 0.45, "reference_y": 0.9},
    ]
    fit_ev = ExposureDiagnostic(gain=2.0, rmse_before=0.29, rmse_after=0.0, count=3)
    res_ev = tone_calibration_plot_data(points_ev, fit_ev, curve=None)
    assert res_ev["severity"] == "exposure_only"
    assert res_ev["ev_shift"] == pytest.approx(1.0)


def test_predict_tone_delta_e_impact_flags_global_regression_as_not_recommended():
    # 3 grays are 8% darker than reference, while 6 chromatics are already exact.
    # Fitting PCHIP to grays and applying globally degrades the chromatic patches.
    labs = {
        "g1": np.array([30.0, 0.0, 0.0]),
        "g2": np.array([55.0, 0.0, 0.0]),
        "g3": np.array([80.0, 0.0, 0.0]),
        "c1": np.array([45.0, 30.0, 20.0]),
        "c2": np.array([60.0, -25.0, 35.0]),
        "c3": np.array([70.0, 15.0, -30.0]),
        "c4": np.array([50.0, 20.0, -15.0]),
        "c5": np.array([65.0, -18.0, -22.0]),
        "c6": np.array([75.0, 10.0, 28.0]),
    }
    reference = LabReference(labs, D50_WHITE_XYZ, "synthetic")
    gray_ids = ("g1", "g2", "g3")
    measurements = []
    for ident, lab in labs.items():
        xyz_ref = reference_lab_to_xyz(lab, D50_WHITE_XYZ)
        xyz_meas = xyz_ref * 0.92 if ident in gray_ids else xyz_ref
        measurements.append((ident, {}, {"xyz_d50": xyz_meas}))

    curve = build_tone_candidate(
        [reference_lab_to_xyz(labs[g], D50_WHITE_XYZ)[1] * 0.92 for g in gray_ids],
        [reference_lab_to_xyz(labs[g], D50_WHITE_XYZ)[1] for g in gray_ids],
    )
    impact = predict_tone_delta_e_impact(measurements, reference, curve=curve, gain=1.08)
    assert impact is not None
    assert impact["count"] == 9
    assert impact["mean_curve"] > impact["mean_before"]
    assert impact["worsens_global"] is True

    points = [
        {
            "id": g,
            "measured_y": float(reference_lab_to_xyz(labs[g], D50_WHITE_XYZ)[1] * 0.92),
            "reference_y": float(reference_lab_to_xyz(labs[g], D50_WHITE_XYZ)[1]),
        }
        for g in gray_ids
    ]
    fit = ExposureDiagnostic(gain=1.0 / 0.92, rmse_before=0.03, rmse_after=0.0, count=3)
    diag = tone_calibration_plot_data(points, fit, curve=curve, delta_e_impact=impact)
    assert diag["severity"] == "not_recommended"
    assert "No recomendado" in diag["recommendation"]

    # Uniformly darkened chart improves globally -> worsens_global is False
    uniform_meas = [
        (ident, {}, {"xyz_d50": reference_lab_to_xyz(lab, D50_WHITE_XYZ) * 0.92})
        for ident, lab in labs.items()
    ]
    uniform_impact = predict_tone_delta_e_impact(uniform_meas, reference, curve=curve, gain=1.0 / 0.92)
    assert uniform_impact is not None
    assert uniform_impact["mean_curve"] < uniform_impact["mean_before"]
    assert uniform_impact["worsens_global"] is False
