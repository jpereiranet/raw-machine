import numpy as np

from scientific_raw.color import D50_WHITE_XYZ
from scientific_raw.measurement.plot_data import graph_data, reference_lab_to_xyz
from scientific_raw.measurement.reference_color import LabReference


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
