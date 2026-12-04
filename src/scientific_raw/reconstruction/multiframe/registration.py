"""Subpixel spatial registration check via phase correlation (H10.2, PS-005)."""

from __future__ import annotations

import numpy as np

from scientific_raw.core.metadata import StrictModel


class RegistrationEstimate(StrictModel):
    """Estimated subpixel shift (dx, dy) and residual relative to nominal shift."""

    dx: float
    dy: float
    residual_px: float
    confidence: float


def estimate_subpixel_shift(
    reference: np.ndarray,
    target: np.ndarray,
    *,
    nominal_dx: float = 0.0,
    nominal_dy: float = 0.0,
) -> RegistrationEstimate:
    """Estimate subpixel translation (dx, dy) from reference to target via phase correlation."""
    ref = np.asarray(reference, dtype=np.float64)
    tgt = np.asarray(target, dtype=np.float64)
    h, w = ref.shape

    # Apply Hann window to suppress boundary wrap-around
    wy = np.hanning(h)[:, None]
    wx = np.hanning(w)[None, :]
    win = wy * wx

    f_ref = np.fft.fft2((ref - np.mean(ref)) * win)
    f_tgt = np.fft.fft2((tgt - np.mean(tgt)) * win)
    cross_power = f_tgt * np.conj(f_ref)
    mag = np.abs(cross_power)
    mag_thresh = max(1e-3 * float(np.max(mag)), 1e-12)
    cross_norm = np.divide(
        cross_power, mag, out=np.zeros_like(cross_power), where=mag > mag_thresh
    )
    corr = np.real(np.fft.ifft2(cross_norm))

    peak_y, peak_x = np.unravel_index(np.argmax(corr), corr.shape)
    peak_val = float(corr[peak_y, peak_x])

    # Parabolic subpixel peak refinement
    ym1 = corr[(peak_y - 1) % h, peak_x]
    yp1 = corr[(peak_y + 1) % h, peak_x]
    denom_y = 2.0 * (ym1 - 2.0 * peak_val + yp1)
    sub_y = (ym1 - yp1) / denom_y if abs(denom_y) > 1e-12 else 0.0

    xm1 = corr[peak_y, (peak_x - 1) % w]
    xp1 = corr[peak_y, (peak_x + 1) % w]
    denom_x = 2.0 * (xm1 - 2.0 * peak_val + xp1)
    sub_x = (xm1 - xp1) / denom_x if abs(denom_x) > 1e-12 else 0.0

    dy = float(peak_y + sub_y)
    if dy > h / 2.0:
        dy -= h
    dx = float(peak_x + sub_x)
    if dx > w / 2.0:
        dx -= w

    residual = float(np.hypot(dx - nominal_dx, dy - nominal_dy))
    return RegistrationEstimate(
        dx=dx,
        dy=dy,
        residual_px=residual,
        confidence=float(np.clip(peak_val, 0.0, 1.0)),
    )
