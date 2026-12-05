import numpy as np
import pytest

from scientific_raw.measurement.tone_curve import build_tone_candidate, evaluate_tone_candidate, apply_proportional_tail_curve


def test_candidate_matches_nodes_without_changing_chromatic_ratios():
    curve = build_tone_candidate([.4, .1, .2], [.5, .15, .3])
    xyz = np.array([[.2, .1, .05], [.3, .2, .2], [.8, .4, .6]])
    result = evaluate_tone_candidate(curve, xyz)
    np.testing.assert_allclose(result[:, 1], [.15, .3, .5], atol=1e-14)
    np.testing.assert_allclose(result[:, 0] / result[:, 1], xyz[:, 0] / xyz[:, 1])
    assert curve.application_policy == "diagnostic_only"


def test_candidate_refuses_unsafe_or_unidentified_domain():
    with pytest.raises(ValueError):
        build_tone_candidate([.1, .2, .3], [.2, .4, .3])
    with pytest.raises(ValueError):
        build_tone_candidate([.1, .1, .3], [.1, .2, .3])
    curve = build_tone_candidate([.1, .2, .3], [.1, .2, .3])
    with pytest.raises(ValueError, match="extrapolación"):
        evaluate_tone_candidate(curve, [[.1, .09, .1]])


def test_explicit_proportional_tail_preserves_ratios_and_no_clipping():
    curve = build_tone_candidate([.1, .2, .4], [.2, .3, .8])
    xyz = np.array([[-.1, -.1, -.1], [0, 0, 0], [.05, .05, .05], [.2, .2, .2], [1., 1., 1.]])
    result = apply_proportional_tail_curve(curve, xyz)
    np.testing.assert_allclose(result[:, 1], [-.2, 0, .1, .3, 2.])
