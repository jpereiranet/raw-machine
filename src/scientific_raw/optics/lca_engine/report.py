"""Optional diagnostic export; figures never used as decision inputs."""

import json
from pathlib import Path

import numpy as np
from scipy.special import erf


def export_report(result, directory, *, max_esf=6):
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    d = Path(directory)
    d.mkdir(parents=True, exist_ok=True)
    (d / "diagnostic.json").write_text(
        json.dumps(result.to_dict(), indent=2, allow_nan=False), encoding="utf8"
    )
    obs = [o for o in result.observations if o["accepted"]]
    rejected = [o for o in result.observations if not o["accepted"]]
    if obs or rejected:
        fig, ax = plt.subplots(figsize=(8, 5))
        for rows, label, marker in [(obs, "Accepted", "o"), (rejected, "Rejected", "x")]:
            if rows:
                ax.scatter(
                    [o["x"] for o in rows], [o["y"] for o in rows], label=label, marker=marker, s=16
                )
        ax.invert_yaxis()
        ax.set_aspect("equal")
        ax.legend()
        ax.set(xlabel="Sensor x (px)", ylabel="Sensor y (px)", title="Measured ROI centers")
        fig.tight_layout()
        fig.savefig(d / "roi.png", dpi=150)
        plt.close(fig)
    if result.profile is not None:
        p = result.profile
        fig, ax = plt.subplots(figsize=(8, 5))
        r = np.linspace(0, 1, 300)
        for c, color in [("R", "tab:red"), ("B", "tab:blue")]:
            coeff = p.red if c == "R" else p.blue
            pred = p.radius * sum(k * r ** (2 * i + 1) for i, k in enumerate(coeff))
            ax.plot(r, pred, color=color, label=f"{c}-G radial model")
            info = result.statistics.get("channels", {}).get(c, {})
            if info.get("selected"):
                cov = np.asarray(info["covariance_coefficients_px2"])
                D = r[:, None] ** (1 + 2 * np.arange(len(coeff)))
                se = np.sqrt(np.maximum(0, np.einsum("ij,jk,ik->i", D, cov, D)))
                ax.fill_between(r, pred - 2 * se, pred + 2 * se, color=color, alpha=0.14)
            for o in obs:
                q = np.array([o["x"], o["y"]]) - p.center
                rad = np.linalg.norm(q)
                cos = np.dot(q, o["normal"]) / max(rad, 1e-12)
                if abs(cos) > 0.7:
                    ax.scatter(rad / p.radius, o["shift"][c] / cos, s=12, alpha=0.4, color=color)
        ax.axhline(0, color=".5", lw=0.8)
        ax.set(
            xlabel="Normalized radius",
            ylabel="Radial displacement (sensor px)",
            title="Radial model (translation excluded)",
        )
        ax.legend()
        fig.tight_layout()
        fig.savefig(d / "radial.png", dpi=150)
        plt.close(fig)
    pairs = {(o["x"], o["y"]): o for o in result.after if o["accepted"]}
    # Prefer paired observations to show actual remeasurement.
    obs.sort(
        key=lambda o: ((o["x"], o["y"]) in pairs, max(abs(v) for v in o["shift"].values())),
        reverse=True,
    )
    for i, o in enumerate(obs[:max_esf]):
        a = pairs.get((o["x"], o["y"]))
        fig, axes = plt.subplots(1, 2 if a else 1, figsize=(10 if a else 6, 4), squeeze=False)
        for ax, row, title in zip(
            axes.ravel(), [o, a] if a else [o], ["Before", "After (candidate)"], strict=False
        ):
            for c, color in [("R", "tab:red"), ("G", "tab:green"), ("B", "tab:blue")]:
                f = row["profiles"][c]
                t = np.linspace(-8, 8, 300)
                ax.scatter(f["t"], f["esf"], s=6, color=color, alpha=0.4)
                ax.plot(
                    t,
                    0.5 * (1 + erf((t - f["mu"]) / (np.sqrt(2) * f["sigma"]))),
                    color=color,
                    label=f"{c}: {f['mu']:.3f} px",
                )
            ax.set(
                xlim=(-8, 8),
                xlabel="Normal coordinate (sensor px)",
                ylabel="Normalized ESF",
                title=title,
            )
            ax.legend()
        fig.suptitle(f"ROI ({o['x']}, {o['y']}) — {result.status}")
        fig.tight_layout()
        fig.savefig(d / f"esf_{i:02d}.png", dpi=150)
        plt.close(fig)
    return d
