"""Unit tests for CFA pattern classification, layout detection, and RawPyDecoder."""

from pathlib import Path

import numpy as np
import pytest

from scientific_raw.core import ErrorCode, Layout, ScientificRawError
from scientific_raw.decoders import (
    RawPyDecoder,
    bayer_plane_masks,
    cfa_pattern_to_string,
    classify_bayer_pattern,
    detect_layout,
)


def test_classify_bayer_pattern_respects_custom_color_desc() -> None:
    # Non-RGBG color_desc order (e.g., B G R G)
    raw_pattern = np.array([[1, 0], [2, 3]], dtype=np.uint8)
    vis = classify_bayer_pattern(raw_pattern, b"BGRG")
    assert vis == (("G1", "B"), ("R", "G2"))
    assert cfa_pattern_to_string(vis) == "GBRG"


def test_detect_layout_never_mislabels_xtrans_mono_or_rgb() -> None:
    assert (
        detect_layout(
            num_colors=3,
            color_desc=b"RGBG",
            raw_pattern=np.zeros((6, 6), dtype=np.uint8),
        )
        == Layout.XTRANS
    )
    assert (
        detect_layout(num_colors=1, color_desc=b"G", raw_pattern=None)
        == Layout.MONOCHROME
    )
    assert (
        detect_layout(
            num_colors=3,
            color_desc=b"RGB",
            raw_pattern=None,
            is_three_channel_rgb=True,
        )
        == Layout.LINEAR_RGB
    )


def test_bayer_plane_masks_odd_shape_and_phase_offset() -> None:
    vis = (("G1", "B"), ("R", "G2"))
    masks = bayer_plane_masks((5, 7), vis, phase_offset=(1, 1))
    total = sum(np.count_nonzero(m) for m in masks.values())
    assert total == 35
    # With phase_offset=(1, 1), pixel (0, 0) lands on pattern (1, 1) -> G2
    assert masks["G2"][0, 0]
    assert masks["R"][0, 1]


def test_rawpy_decoder_missing_file_raises_unsupported_input(tmp_path: Path) -> None:
    decoder = RawPyDecoder()
    with pytest.raises(ScientificRawError) as exc_info:
        decoder.inspect(tmp_path / "missing.NEF")
    assert exc_info.value.code == ErrorCode.UNSUPPORTED_INPUT
