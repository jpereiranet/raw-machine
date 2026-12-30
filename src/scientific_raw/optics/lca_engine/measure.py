"""Sparse native-CFA edge measurements. No RGB demosaicing."""

from dataclasses import dataclass

import numpy as np
from scipy import ndimage as ndi
from scipy.optimize import least_squares
from scipy.special import erf

from .core import Frame


@dataclass(frozen=True)
class Config:
    roi_size: int = 48
    max_rois: int = 180
    candidate_factor: int = 3
    min_coherence: float = 0.65
    min_contrast: float = 0.12
    max_chroma_delta: float = 0.10
    max_fit_error: float = 0.065
    min_snr: float = 10.0
    max_shift: float = 6.0
    max_model_shift: float = 10.0
    max_mu_se: float = 0.20
    max_order: int = 2
    min_rois: int = 12
    min_shift_px: float = 0.10
    min_improvement: float = 0.15
    allow_roi_extrapolation: bool = False

    def __post_init__(self):
        if (
            self.roi_size < 24
            or self.roi_size % 2
            or self.max_rois < self.min_rois
            or self.min_rois < 6
            or self.candidate_factor < 1
            or not 1 <= self.max_order <= 3
            or not 0 < self.max_shift < self.roi_size / 3
            or self.max_model_shift <= 0
        ):
            raise ValueError("Invalid configuration")


def _bounds(frame, roi):
    g = frame.geometry
    if roi is None:
        return (0, 0, g.width, g.height)
    if len(roi) != 4 or any(int(v) != v for v in roi):
        raise ValueError("ROI is integer (x0,y0,x1,y1), exclusive end")
    x0, y0, x1, y1 = map(int, roi)
    if not (0 <= x0 < x1 <= g.width and 0 <= y0 < y1 <= g.height):
        raise ValueError("ROI outside active mosaic")
    return x0, y0, x1, y1


def candidates(frame, cfg, roi=None):
    """One strong coherent edge per small tile, balanced across full-frame radial/azimuth bins."""
    x0, y0, x1, y1 = _bounds(frame, roi)
    a = frame.mosaic
    g = frame.geometry
    half = cfg.roi_size // 2
    # Align proxy grid to full sensor CFA, not ROI origin.
    bx = (x0 + 1) // 2 * 2
    by = (y0 + 1) // 2 * 2
    ex = x1 // 2 * 2
    ey = y1 // 2 * 2
    if x1 - x0 < cfg.roi_size or y1 - y0 < cfg.roi_size:
        return []
    planes = []
    for i, c in enumerate(g.cfa):
        if c == "G":
            ox = i % 2
            oy = i // 2
            sl = (slice(by + oy, ey, 2), slice(bx + ox, ex, 2))
            p = a[sl].astype(np.float32, copy=True)
            if frame.valid is not None:
                p[~frame.valid[sl]] = np.nan
            planes.append(p)
    proxy = (planes[0] + planes[1]) * 0.5
    proxy = np.nan_to_num(proxy, nan=0.0, posinf=0.0, neginf=0.0)
    gx = ndi.sobel(proxy, axis=1)
    gy = ndi.sobel(proxy, axis=0)
    xx = ndi.uniform_filter(gx * gx, 5)
    yy = ndi.uniform_filter(gy * gy, 5)
    xy = ndi.uniform_filter(gx * gy, 5)
    coh = np.sqrt(np.maximum((xx - yy) ** 2 + 4 * xy * xy, 0)) / (xx + yy + 1e-20)
    ang = 0.5 * np.arctan2(2 * xy, xx - yy)
    score = np.hypot(gx, gy) * coh
    score[coh < cfg.min_coherence] = 0
    # Keep only ROIs wholly within user selection and avoid duplicated adjacent detections.
    xxp = bx + 2 * np.arange(proxy.shape[1]) + 0.5
    yyp = by + 2 * np.arange(proxy.shape[0]) + 0.5
    if roi is None:
        score[:, (xxp < x0 + half) | (xxp > x1 - half)] = 0
        score[(yyp < y0 + half) | (yyp > y1 - half), :] = 0
    cx, cy = g.center
    R = np.hypot(cx, cy)
    bins = {}
    step = max(8, cfg.roi_size // 2)
    for j in range(0, score.shape[0], step):
        for i in range(0, score.shape[1], step):
            p = score[j : j + step, i : i + step]
            idx = np.argmax(p)
            jj, ii = np.unravel_index(idx, p.shape)
            jj += j
            ii += i
            if score[jj, ii] <= 0:
                continue
            x = int(np.clip(round(xxp[ii]), x0 + half, x1 - half))
            y = int(np.clip(round(yyp[jj]), y0 + half, y1 - half))
            theta = float(ang[jj, ii])
            nx, ny = np.cos(theta), np.sin(theta)
            if nx * gx[jj, ii] + ny * gy[jj, ii] < 0:
                theta += np.pi
                nx, ny = -nx, -ny
            qx, qy = x - cx, y - cy
            r = np.hypot(qx, qy) / R
            sensitivity = abs(nx * qx + ny * qy) / (np.hypot(qx, qy) + 1e-12)
            merit = float(score[jj, ii]) * (0.15 + 0.85 * sensitivity) * (0.25 + 0.75 * r)
            key = (min(5, int(r * 6)), int((np.arctan2(qy, qx) + np.pi) / (2 * np.pi) * 8) % 8)
            bins.setdefault(key, []).append((merit, x, y, theta))
    for b in bins.values():
        b.sort(reverse=True)
    out = []
    while bins and len(out) < cfg.max_rois * cfg.candidate_factor:
        for k in sorted(list(bins)):
            out.append(bins[k].pop(0))
            if not bins[k]:
                del bins[k]
            if len(out) >= cfg.max_rois * cfg.candidate_factor:
                break
    return out


def _mad(v):
    return float(1.4826 * np.median(np.abs(v - np.median(v)))) if len(v) else np.inf


def _esf(t, mu, sigma):
    return 0.5 * (1 + erf((t - mu) / (np.sqrt(2) * sigma)))


def _fit(x, y, z, theta, cfg, refine=False):
    t = x * np.cos(theta) + y * np.sin(theta)
    h = cfg.roi_size / 2
    low = z[t < -h * 0.45]
    high = z[t > h * 0.45]
    if min(len(low), len(high)) < 12:
        raise ValueError("insufficient_plateaus")
    a = float(np.median(low))
    b = float(np.median(high) - a)
    noise = max(_mad(low), _mad(high), 1e-12)
    if b <= 0 or b / (abs(a) + abs(a + b) + 1e-12) < cfg.min_contrast:
        raise ValueError("contrast_or_polarity")
    if b / noise < cfg.min_snr:
        raise ValueError("low_snr_or_texture")
    zn = (z - a) / b
    fs = float(np.clip(noise / b, 0.005, 0.08))
    max_mu = cfg.max_shift + 3

    def residual(p):
        ang = theta + (p[4] if refine else 0)
        tt = x * np.cos(ang) + y * np.sin(ang)
        return p[0] + p[1] * _esf(tt, p[2], p[3]) - zn

    p0 = [0, 1, 0, 1.3]
    lower = [-0.4, 0.5, -max_mu, 0.30]
    upper = [0.4, 1.5, max_mu, 5.0]
    if refine:
        p0.append(0)
        lower.append(-0.26)
        upper.append(0.26)

    def jac(p):
        ang = theta + (p[4] if refine else 0)
        tt = x * np.cos(ang) + y * np.sin(ang)
        zz = (tt - p[2]) / p[3]
        slope = p[1] * np.exp(-0.5 * zz * zz) / (np.sqrt(2 * np.pi) * p[3])
        columns = [np.ones_like(tt), _esf(tt, p[2], p[3]), -slope, -slope * zz]
        if refine:
            columns.append(slope * (-x * np.sin(ang) + y * np.cos(ang)))
        return np.column_stack(columns)

    opt = least_squares(
        residual, p0, jac=jac, bounds=(lower, upper), loss="soft_l1", f_scale=fs, max_nfev=35
    )
    p = opt.x
    ang = theta + (p[4] if refine else 0)
    t = x * np.cos(ang) + y * np.sin(ang)
    err = float(np.sqrt(np.mean(residual(p) ** 2)))
    if (
        not opt.success
        or err > cfg.max_fit_error
        or abs(p[2]) > max_mu - 0.05
        or p[3] >= 4.98
        or (refine and abs(p[4]) >= 0.259)
    ):
        raise ValueError("poor_esf_fit")
    # Check that native CFA sampling actually constrains the transition.
    transition = t[np.abs(t - p[2]) < max(1.5, 2 * p[3])]
    if len(np.unique(np.floor(transition * 4))) < 5:
        raise ValueError("insufficient_subpixel_phases")
    # Approximate conditional standard error; not calibrated metrological uncertainty.
    if np.linalg.matrix_rank(opt.jac) < len(p):
        raise ValueError("singular_esf_fit")
    cov = np.linalg.pinv(opt.jac.T @ opt.jac) * max(fs**2, err**2)
    se = float(np.sqrt(max(cov[2, 2], 0)))
    if not np.isfinite(se) or se > cfg.max_mu_se:
        raise ValueError("uncertain_edge_position")
    lo = a + b * p[0]
    amp = b * p[1]
    norm = (z - lo) / amp
    bins = np.floor(t * 4).astype(int)
    keys = np.unique(bins)
    # Binned diagnostic only; fitting uses native samples.
    bt = []
    bz = []
    for k in keys:
        sel = bins == k
        bt.append(float(np.mean(t[sel])))
        bz.append(float(np.median(norm[sel])))
    return {
        "mu": float(p[2]),
        "sigma": float(p[3]),
        "se": se,
        "dark": float(lo),
        "bright": float(lo + amp),
        "error": err,
        "snr": float(b / noise),
        "t": bt,
        "esf": bz,
    }, ang


def measure_at(frame: Frame, cfg: Config, x: int, y: int, theta: float, roi=None):
    half = cfg.roi_size // 2
    x0 = x - half
    y0 = y - half
    x1 = x + half
    y1 = y + half
    row = {"x": int(x), "y": int(y), "theta": float(theta), "accepted": False}
    try:
        bx, by, ex, ey = _bounds(frame, roi)
        if not (bx <= x0 < x1 <= ex and by <= y0 < y1 <= ey):
            raise ValueError("roi_boundary")
        a = frame.mosaic[y0:y1, x0:x1]
        yy, xx = np.mgrid[y0:y1, x0:x1]
        pattern = np.array(list(frame.cfa)).reshape(2, 2)
        cc = pattern[yy % 2, xx % 2]
        ok = np.isfinite(a)
        if frame.valid is not None:
            ok &= frame.valid[y0:y1, x0:x1]
        if frame.white_level is not None:
            ok &= a < 0.98 * frame.white_level
        if np.mean(ok) < 0.95:
            raise ValueError("invalid_or_saturated")
        profiles = {}
        for c in ("G", "R", "B"):
            sel = (cc == c) & ok
            profiles[c], ang = _fit(
                (xx[sel] - x).astype(float),
                (yy[sel] - y).astype(float),
                a[sel].astype(float),
                theta,
                cfg,
                refine=(c == "G"),
            )
            if c == "G":
                theta = ang
        dark = np.array([profiles[c]["dark"] for c in "RGB"])
        bright = np.array([profiles[c]["bright"] for c in "RGB"])
        if np.any(bright <= 0):
            raise ValueError("nonpositive_bright_plateau")
        ratio = dark / bright
        chroma = float(np.ptp(ratio))
        if chroma > cfg.max_chroma_delta:
            raise ValueError("chromatic_transition")
        d = {c: profiles[c]["mu"] - profiles["G"]["mu"] for c in "RB"}
        if max(map(abs, d.values())) > cfg.max_shift:
            raise ValueError("shift_out_of_range")
        row.update(
            accepted=True,
            theta=float(theta),
            normal=[float(np.cos(theta)), float(np.sin(theta))],
            shift=d,
            se={c: float(np.hypot(profiles[c]["se"], profiles["G"]["se"])) for c in "RB"},
            chroma_delta=chroma,
            profiles=profiles,
        )
    except (ValueError, np.linalg.LinAlgError, FloatingPointError) as e:
        row["reason"] = str(e)
    return row


def measure_lca(frame, *, roi=None, config=None):
    cfg = config or Config()
    out = []
    accepted = 0
    for score, x, y, theta in candidates(frame, cfg, roi):
        # Avoid overlapping accepted ROIs, important for holdout and uncertainty.
        if any(
            o["accepted"] and abs(o["x"] - x) < cfg.roi_size and abs(o["y"] - y) < cfg.roi_size
            for o in out
        ):
            continue
        o = measure_at(frame, cfg, x, y, theta, roi)
        o["score"] = score
        out.append(o)
        accepted += int(o["accepted"])
        if accepted >= cfg.max_rois:
            break
    return out
