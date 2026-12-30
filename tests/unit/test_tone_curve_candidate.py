import numpy as np
import pytest

from scientific_raw.measurement.tone_curve import (
    apply_proportional_tail_curve,
    build_tone_candidate,
    evaluate_tone_candidate,
)


def test_candidate_matches_nodes_without_changing_chromatic_ratios():
    curve = build_tone_candidate([0.4, 0.1, 0.2], [0.5, 0.15, 0.3])
    xyz = np.array([[0.2, 0.1, 0.05], [0.3, 0.2, 0.2], [0.8, 0.4, 0.6]])
    result = evaluate_tone_candidate(curve, xyz)
    np.testing.assert_allclose(result[:, 1], [0.15, 0.3, 0.5], atol=1e-14)
    np.testing.assert_allclose(result[:, 0] / result[:, 1], xyz[:, 0] / xyz[:, 1])
    assert curve.application_policy == "diagnostic_only"


def test_candidate_refuses_unsafe_or_unidentified_domain():
    with pytest.raises(ValueError):
        build_tone_candidate([0.1, 0.2, 0.3], [0.2, 0.4, 0.3])
    with pytest.raises(ValueError):
        build_tone_candidate([0.1, 0.1, 0.3], [0.1, 0.2, 0.3])
    curve = build_tone_candidate([0.1, 0.2, 0.3], [0.1, 0.2, 0.3])
    with pytest.raises(ValueError, match="extrapolation"):
        evaluate_tone_candidate(curve, [[0.1, 0.09, 0.1]])


def test_explicit_proportional_tail_preserves_ratios_and_no_clipping():
    curve = build_tone_candidate([0.1, 0.2, 0.4], [0.2, 0.3, 0.8])
    xyz = np.array(
        [[-0.1, -0.1, -0.1], [0, 0, 0], [0.05, 0.05, 0.05], [0.2, 0.2, 0.2], [1.0, 1.0, 1.0]]
    )
    result = apply_proportional_tail_curve(curve, xyz)
    np.testing.assert_allclose(result[:, 1], [-0.2, 0, 0.1, 0.3, 2.0])
