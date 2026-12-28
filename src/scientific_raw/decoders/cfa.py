"""CFA pattern classification, layout detection, and plane mask utilities."""

from __future__ import annotations

import numpy as np

from scientific_raw.core.domains import Layout
from scientific_raw.core.errors import ErrorCode, ScientificRawError

CFA_PLANE_ORDER: tuple[str, ...] = ("R", "G1", "G2", "B")


def decode_color_desc(color_desc: bytes | str) -> str:
    """Decode LibRaw/rawpy color_desc into an ASCII string."""
    if isinstance(color_desc, bytes):
        return color_desc.decode("ascii", errors="strict")
    return color_desc


def shift_bayer_pattern(
    raw_pattern: np.ndarray,
    *,
    phase_x: int = 0,
    phase_y: int = 0,
) -> np.ndarray:
    """Shift a 2x2 full-frame raw_pattern to the visible origin (phase_x, phase_y).

    In rawpy/LibRaw, ``raw_pattern`` corresponds to full-frame ``raw_image[0:2, 0:2]``,
    whereas ``raw_image_visible`` starts at ``(top_margin, left_margin)``.
    """
    pattern = np.asarray(raw_pattern)
    if pattern.shape != (2, 2):
        raise ScientificRawError(
            ErrorCode.UNSUPPORTED_INPUT,
            f"Expected 2x2 Bayer raw_pattern, got shape {pattern.shape}",
        )
    return np.roll(pattern, shift=(-(int(phase_y) % 2), -(int(phase_x) % 2)), axis=(0, 1))


def classify_bayer_pattern(
    raw_pattern: np.ndarray,
    color_desc: bytes | str,
) -> tuple[tuple[str, str], tuple[str, str]]:
    """Map a 2x2 raw_pattern and color_desc to explicit R/G1/G2/B plane names.

    Does not assume color_desc == 'RGBG' or a fixed green index (RAW-DEC-001).
    When two positions map to 'G', assigns G1 then G2 in row-major order.
    """
    desc = decode_color_desc(color_desc)
    pattern = np.asarray(raw_pattern)
    if pattern.shape != (2, 2):
        raise ScientificRawError(
            ErrorCode.UNSUPPORTED_INPUT,
            f"Expected 2x2 Bayer raw_pattern, got shape {pattern.shape}",
        )

    grid: list[list[str]] = [["", ""], ["", ""]]
    green_count = 0
    for r in range(2):
        for c in range(2):
            idx = int(pattern[r, c])
            if idx < 0 or idx >= len(desc):
                raise ScientificRawError(
                    ErrorCode.DECODER_STATE_UNKNOWN,
                    f"CFA index {idx} out of bounds for color_desc {desc!r}",
                )
            ch = desc[idx]
            if ch == "G":
                green_count += 1
                grid[r][c] = f"G{green_count}"
            elif ch in ("R", "B"):
                grid[r][c] = ch
            else:
                raise ScientificRawError(
                    ErrorCode.UNSUPPORTED_INPUT,
                    f"Unsupported Bayer color channel {ch!r} in color_desc {desc!r}",
                )

    flat = {grid[0][0], grid[0][1], grid[1][0], grid[1][1]}
    if flat != set(CFA_PLANE_ORDER):
        raise ScientificRawError(
            ErrorCode.UNSUPPORTED_INPUT,
            f"Bayer pattern must contain R, G1, G2, B; got {grid}",
        )
    return ((grid[0][0], grid[0][1]), (grid[1][0], grid[1][1]))


def cfa_pattern_to_string(visible_pattern: tuple[tuple[str, str], tuple[str, str]]) -> str:
    """Convert a 2x2 R/G1/G2/B pattern to a 4-char string such as 'GBRG'."""
    chars = []
    for row in visible_pattern:
        for cell in row:
            chars.append("G" if cell in ("G1", "G2") else cell)
    return "".join(chars)


def bayer_plane_masks(
    shape: tuple[int, int],
    visible_pattern: tuple[tuple[str, str], tuple[str, str]],
    phase_offset: tuple[int, int] = (0, 0),
) -> dict[str, np.ndarray]:
    """Build boolean masks for R, G1, G2, B over a (H, W) Bayer array.

    phase_offset is (phase_x, phase_y) in RAW_VISIBLE->RAW_FULL alignment.
    """
    height, width = shape
    phase_x, phase_y = phase_offset
    yy = (np.arange(height)[:, None] + phase_y) % 2
    xx = (np.arange(width)[None, :] + phase_x) % 2

    masks: dict[str, np.ndarray] = {
        plane: np.zeros((height, width), dtype=np.bool_) for plane in CFA_PLANE_ORDER
    }
    for r in range(2):
        for c in range(2):
            plane = visible_pattern[r][c]
            masks[plane] |= (yy == r) & (xx == c)
    return masks


def detect_layout(
    *,
    num_colors: int,
    color_desc: bytes | str,
    raw_pattern: np.ndarray | None,
    is_three_channel_rgb: bool = False,
) -> Layout:
    """Classify sensor/image layout without mislabeling X-Trans, mono, or linear RGB as Bayer."""
    if is_three_channel_rgb:
        return Layout.LINEAR_RGB
    if num_colors == 1:
        return Layout.MONOCHROME
    if raw_pattern is None:
        return Layout.LINEAR_RGB
    pattern = np.asarray(raw_pattern)
    if pattern.shape == (6, 6):
        return Layout.XTRANS
    if pattern.shape == (2, 2):
        desc = decode_color_desc(color_desc)
        if set(desc[:4]) >= {"R", "G", "B"}:
            return Layout.BAYER
    raise ScientificRawError(
        ErrorCode.UNSUPPORTED_INPUT,
        f"Unsupported sensor layout: num_colors={num_colors}, pattern_shape={pattern.shape}",
    )
