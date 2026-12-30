"""Robust radial fitting with spatial holdout. Coefficients normalized to corner displacement."""

from dataclasses import dataclass

import numpy as np

from .core import Profile
from .measure import Config


@dataclass
class Estimate:
    status: str
    profile: Profile | None
    statistics: dict
    train: list
    holdout: list


def design(obs, geometry, order):
    p = Profile(geometry)
    xy = np.array(
        [
            [
                o["x"] + o["profiles"]["G"]["mu"] * o["normal"][0],
                o["y"] + o["profiles"]["G"]["mu"] * o["normal"][1],
            ]
            for o in obs
        ]
    )
    q = (xy - np.array(p.center)) / p.radius
    n = np.array([o["normal"] for o in obs])
    r2 = np.sum(q * q, axis=1)
    projection = np.sum(q * n, axis=1)
    return projection[:, None] * r2[:, None] ** np.arange(order), q


def rms(x):
    return float(np.sqrt(np.mean(np.asarray(x) ** 2)))


def _fit(A, b, se):
    w = 1 / np.maximum(se, 0.025) ** 2
    base = w.copy()
    if np.linalg.matrix_rank(A) < A.shape[1] or np.linalg.cond(A * np.sqrt(w[:, None])) > 1000:
        raise ValueError("ill_conditioned")
    for _ in range(12):
        x = np.linalg.lstsq(A * np.sqrt(w[:, None]), b * np.sqrt(w), rcond=None)[0]
        res = b - A @ x
        scale = max(0.035, 1.4826 * np.median(np.abs(res - np.median(res))))
        w = base * np.minimum(1, 1.345 * scale / np.maximum(np.abs(res), 1e-12))
    # Approximate conditional model covariance with residual variance floor.
    cov = np.linalg.pinv(A.T @ (w[:, None] * A)) * max(
        1.0, float(np.sum(w * res**2) / max(1, len(b) - len(x)))
    )
    return x, cov


def fit_lca(observations, geometry, *, config=None, roi=None):
    cfg = config or Config()
    obs = [o for o in observations if o["accepted"]]
    stats = {"accepted": len(obs), "rejected": len(observations) - len(obs), "roi": roi}
    if not obs:
        return Estimate("INSUFFICIENT_FEATURES", None, stats, [], [])
    A, q = design(obs, geometry, 1)
    r = np.linalg.norm(q, axis=1)
    sensitivity = np.abs(A[:, 0])
    sectors = ((np.arctan2(q[:, 1], q[:, 0]) + np.pi) / (2 * np.pi) * 8).astype(int) % 8
    stats.update(
        radial_min=float(r.min()),
        radial_max=float(r.max()),
        sectors=int(len(set(sectors))),
        max_projected_leverage=float(sensitivity.max()),
    )
    if sensitivity.max() < 0.12:
        return Estimate("INSUFFICIENT_COVERAGE", None, stats, [], [])
    low_radius = bool(r.max() < 0.65)
    stats["coverage_warnings"] = ["LOW_RADIAL_COVERAGE"] if low_radius else []
    limited = roi is not None and (
        len(obs) < cfg.min_rois or stats["sectors"] < 4 or low_radius or np.ptp(r) < 0.25
    )
    if not limited and (len(obs) < cfg.min_rois or stats["sectors"] < 4):
        return Estimate("INSUFFICIENT_COVERAGE", None, stats, [], [])
    if limited:
        train = obs
        hold = []
        orders = [1]
    else:
        # Hold out complete, spatially separate ROIs; no final refit using these.
        indices = np.lexsort((r, sectors))
        hold_idx = set(indices[2::4].tolist())
        train = [o for i, o in enumerate(obs) if i not in hold_idx]
        hold = [o for i, o in enumerate(obs) if i in hold_idx]
        orders = list(range(1, cfg.max_order + 1)) if np.ptp(r) > 0.35 and not low_radius else [1]
    stats["extrapolation"] = bool(limited or low_radius)
    stats["independent_of_fit_holdout"] = bool(hold)
    stats["train_count"] = len(train)
    stats["holdout_count"] = len(hold)
    coeffs = {}
    details = {}
    significant = False
    unsupported = False
    # Select order within training data, leaving outer holdout untouched by fitting/order selection.
    if not limited and len(train) >= 12:
        _, qt = design(train, geometry, 1)
        rt = np.linalg.norm(qt, axis=1)
        st = ((np.arctan2(qt[:, 1], qt[:, 0]) + np.pi) / (2 * np.pi) * 8).astype(int) % 8
        inner_idx = set(np.lexsort((rt, st))[2::4].tolist())
        inner_train = [o for i, o in enumerate(train) if i not in inner_idx]
        inner_val = [o for i, o in enumerate(train) if i in inner_idx]
    else:
        inner_train = train
        inner_val = train
        orders = [1]
    stats["model_selection_inner_holdout"] = inner_val is not train
    for c in "RB":
        y = np.array([o["shift"][c] for o in inner_train])
        se = np.array([o["se"][c] for o in inner_train])
        hobs = inner_val
        yh = np.array([o["shift"][c] for o in hobs])
        best = None
        for order in orders:
            if len(inner_train) < max(1, order * 4) and order > 1:
                continue
            A, _ = design(inner_train, geometry, order)
            Ah, _ = design(hobs, geometry, order)
            try:
                x, cov = _fit(A, y, se)
            except ValueError:
                continue
            err = rms(yh - Ah @ x)
            base = rms(yh)
            if best is None or err < best[0] * 0.90:
                best = (err, x, cov, base)
        if best is None:
            return Estimate("MODEL_ILL_CONDITIONED", None, stats, train, hold)
        _, x, _, _ = best
        order = len(x)
        A, _ = design(train, geometry, order)
        y = np.array([o["shift"][c] for o in train])
        se = np.array([o["se"][c] for o in train])
        hobs = hold or train
        yh = np.array([o["shift"][c] for o in hobs])
        Ah, _ = design(hobs, geometry, order)
        try:
            x, cov = _fit(A, y, se)
        except ValueError:
            return Estimate("MODEL_ILL_CONDITIONED", None, stats, train, hold)
        err = rms(yh - Ah @ x)
        base = rms(yh)
        grid = np.linspace(0, 1, 128)
        D = grid[:, None] ** (1 + 2 * np.arange(len(x)))
        pred = D @ x
        peak = float(np.max(np.abs(pred)))
        sepeak = float(np.sqrt(np.max(np.einsum("ij,jk,ik->i", D, cov, D))))
        use = (
            cfg.min_shift_px <= peak <= cfg.max_model_shift
            and peak > 2 * sepeak
            and err < base * (1 - cfg.min_improvement)
        )
        unsupported |= not use and base > max(cfg.min_shift_px, 0.2)
        significant |= use
        coeffs[c] = tuple((x if use else np.zeros_like(x)) / Profile(geometry).radius)
        details[c] = {
            "order": len(x),
            "candidate_corner_px": float(x.sum()),
            "peak_px": peak,
            "approx_max_prediction_se_px": sepeak,
            "baseline_projected_rms_px": base,
            "predicted_residual_rms_px": err,
            "selected": bool(use),
            "covariance_coefficients_px2": cov.tolist(),
        }
    stats["channels"] = details
    try:
        profile = Profile(
            geometry,
            coeffs["R"],
            coeffs["B"],
            source="auto_roi" if roi is not None else "auto",
            metadata={
                "limited_roi_extrapolation": bool(limited),
                "limited_radial_coverage": low_radius,
            },
        )
    except ValueError:
        return Estimate("MODEL_ILL_CONDITIONED", None, stats, train, hold)
    if not significant:
        return Estimate(
            "MODEL_NOT_CONFIRMED" if unsupported else "NO_SIGNIFICANT_LCA",
            profile,
            stats,
            train,
            hold,
        )
    if unsupported:
        return Estimate("MODEL_NOT_CONFIRMED", profile, stats, train, hold)
    status = (
        "ROI_EXTRAPOLATION_REQUIRED" if limited and not cfg.allow_roi_extrapolation else "ESTIMATED"
    )
    return Estimate(status, profile, stats, train, hold)
