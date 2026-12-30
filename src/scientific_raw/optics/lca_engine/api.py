from collections import Counter
from dataclasses import asdict, dataclass

import numpy as np

from .core import Frame, Profile
from .estimate import fit_lca, rms
from .measure import Config, measure_at, measure_lca
from .resample import Correction, apply_lca


@dataclass
class Result:
    status: str
    correction: Correction
    profile: Profile | None
    applied: bool
    statistics: dict
    observations: list
    after: list

    def to_dict(self):
        return {
            "status": self.status,
            "applied": self.applied,
            "profile": None if self.profile is None else self.profile.to_dict(),
            "statistics": self.statistics,
            "observations": self.observations,
            "after": self.after,
            "invalid_fraction": self.correction.invalid_fraction,
            "backend": self.correction.backend,
            "interpolation": self.correction.interpolation,
        }


def _identity(frame, interpolation, backend):
    valid = np.isfinite(frame.mosaic)
    if frame.valid is not None:
        valid &= frame.valid
    return Correction(frame.mosaic.copy(), valid, float(1 - np.mean(valid)), backend, interpolation)


def process(
    frame: Frame,
    *,
    mode="auto",
    roi=None,
    profile=None,
    config=None,
    interpolation="catmull_rom",
    backend="cpu",
    diagnose=True,
):
    """ROI is estimation support only; correction always covers full active CFA."""
    cfg = config or Config()
    obs = []
    after = []
    stats = {"mode": mode, "roi": roi, "units": "full_active_sensor_pixels", "config": asdict(cfg)}
    ident = _identity(frame, interpolation, backend)
    if mode == "disabled":
        return Result("DISABLED", ident, None, False, stats, obs, after)
    if mode not in ("auto", "auto_roi", "manual", "profile"):
        raise ValueError(mode)
    if mode == "auto_roi" and roi is None:
        raise ValueError("auto_roi requires ROI")
    if mode == "auto" and roi is not None:
        raise ValueError("Use auto_roi for a restricted estimation domain")
    automatic = mode in ("auto", "auto_roi")
    if not automatic and (profile is None or profile.geometry != frame.geometry):
        raise ValueError("Manual/profile mode requires a matching Profile")
    if automatic and profile is not None:
        raise ValueError("Automatic mode cannot also apply an external profile")
    if automatic or diagnose:
        obs = measure_lca(frame, roi=roi, config=cfg)
    stats["rejection_counts"] = dict(Counter(o.get("reason", "accepted") for o in obs))
    if automatic:
        est = fit_lca(obs, frame.geometry, config=cfg, roi=roi)
        stats.update(est.statistics)
        profile = est.profile
        if est.status != "ESTIMATED":
            return Result(est.status, ident, profile, False, stats, obs, after)
        check = est.holdout or est.train
    else:
        if profile is None:
            raise ValueError("Manual/profile mode requires a Profile")
        check = [o for o in obs if o["accepted"]]
    if profile.geometry != frame.geometry:
        raise ValueError("Profile geometry/CFA mismatch")
    if profile.identity:
        return Result(
            "NO_SIGNIFICANT_LCA" if automatic else "IDENTITY",
            ident,
            profile,
            False,
            stats,
            obs,
            after,
        )
    correction = apply_lca(frame, profile, interpolation=interpolation, backend=backend)
    new = Frame(correction.mosaic, frame.cfa, correction.valid, frame.white_level)
    paired = []
    for o in check:
        m = measure_at(new, cfg, o["x"], o["y"], o["theta"], roi)
        after.append(m)
        if m["accepted"]:
            paired.append((o, m))
    stats["verification"] = {
        "attempted": len(check),
        "paired": len(paired),
        "independent_of_fit": bool(automatic and est.holdout),
    }
    improved = True
    if paired:
        for c in "RB":
            pre = rms([a["shift"][c] for a, b in paired])
            post = rms([b["shift"][c] for a, b in paired])
            stats["verification"][c] = {
                "before_projected_rms_px": pre,
                "after_projected_rms_px": post,
                "median_sigma_ratio": float(
                    np.median(
                        [b["profiles"][c]["sigma"] / a["profiles"][c]["sigma"] for a, b in paired]
                    )
                ),
            }
            if (
                automatic
                and stats["channels"][c]["selected"]
                and post > pre * (1 - cfg.min_improvement)
            ):
                improved = False
            if automatic and not stats["channels"][c]["selected"] and post > pre + 0.05:
                improved = False
    if automatic and (not paired or len(paired) < 0.7 * len(check) or not improved):
        return Result("VALIDATION_FAILED", ident, profile, False, stats, obs, after)
    if automatic:
        status = (
            "CORRECTION_APPLIED_LOCAL_EVIDENCE"
            if stats.get("extrapolation")
            else "CORRECTION_APPLIED"
        )
    else:
        status = "CORRECTION_APPLIED_UNVERIFIED"  # explicitly requested, observations descriptive, no automatic guarantee
    return Result(status, correction, profile, True, stats, obs, after)
