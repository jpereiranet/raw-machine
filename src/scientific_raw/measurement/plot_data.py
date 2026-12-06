"""Build chart data from explicitly associated provisional measurements."""
from __future__ import annotations

from typing import Any

import numpy as np

from scientific_raw.color import xyz_d50_to_working_rgb
from scientific_raw.measurement.reference_color import LabReference, delta_e_for_xyz
from scientific_raw.measurement.tone_curve import ToneCurve, apply_proportional_tail_curve
from scientific_raw.measurement.tonal import ExposureDiagnostic
from scientific_raw.measurement.white_balance import NeutralDiagnostic


def reference_lab_to_xyz(lab: np.ndarray, white: np.ndarray) -> np.ndarray:
    lab = np.asarray(lab, dtype=np.float64)
    white = np.asarray(white, dtype=np.float64)
    fy = (lab[0] + 16) / 116
    f = np.array([fy + lab[1] / 500, fy, fy - lab[2] / 200])
    delta = 6 / 29
    return white * np.where(f > delta, f**3, 3 * delta**2 * (f - 4/29))


def graph_data(measurements: list[tuple[str, dict, dict]], reference: LabReference | None,
               neutral_sequence: tuple[str, ...]) -> tuple[list[dict], list[dict]]:
    """Return ΔE00 bars and neutral OECF points, without fabricating missing data."""
    if reference is None:
        return [], []
    bars = []
    by_id = {}
    for ident, _, color in measurements:
        by_id[ident] = color
        lab = reference.labs.get(ident)
        error = color.get("delta_e")
        if lab is None or error is None or not np.isfinite(error):
            continue
        xyz = reference_lab_to_xyz(lab, reference.white_xyz)
        rgb = xyz_d50_to_working_rgb(xyz, color_space="srgb", dtype="float64")
        # Clipping and encoding are for bar appearance only, never for measurement.
        rgb = np.clip(rgb, 0, 1)
        encoded = np.where(rgb <= 0.0031308, 12.92 * rgb, 1.055 * rgb**(1/2.4) - 0.055)
        bars.append({"id": ident, "delta_e": float(error), "color": tuple(np.rint(encoded * 255).astype(int))})
    points = []
    for ident in neutral_sequence:
        lab = reference.labs.get(ident)
        measured = by_id.get(ident, {}).get("xyz_d50")
        if lab is None or measured is None:
            continue
        reference_y = float(reference_lab_to_xyz(lab, reference.white_xyz)[1] / reference.white_xyz[1])
        measured_y = float(np.asarray(measured)[1] / reference.white_xyz[1])
        if np.isfinite(reference_y) and np.isfinite(measured_y) and reference_y >= 0:
            points.append({"id": ident, "reference_y": reference_y, "measured_y": measured_y})
    points.sort(key=lambda point: point["reference_y"])
    return bars, points


def wb_calibration_plot_data(
    measurements: list[tuple[str, dict, dict]],
    reference: LabReference,
    neutral_sequence: tuple[str, ...],
    *,
    used_ids: tuple[str, ...] | None = None,
    initial_neutral: tuple[float, float, float] | None = None,
    candidate: NeutralDiagnostic | None = None,
    delta_e_impact: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Compute before/after neutral chromaticity curves and severity indicator."""
    by_id = {ident: color for ident, _, color in measurements}
    rows: list[tuple[float, str, float, float]] = []
    for ident in neutral_sequence:
        color = by_id.get(ident)
        ref_lab = reference.labs.get(ident)
        if color is None or ref_lab is None or color.get("lab") is None:
            continue
        ref_y = float(reference_lab_to_xyz(ref_lab, reference.white_xyz)[1] / reference.white_xyz[1])
        delta = np.asarray(color["lab"], dtype=np.float64)[1:] - np.asarray(ref_lab, dtype=np.float64)[1:]
        if np.isfinite(ref_y) and np.isfinite(delta).all():
            rows.append((ref_y, ident, float(delta[0]), float(delta[1])))
    rows.sort(key=lambda r: r[0])

    x = np.array([r[0] for r in rows], dtype=np.float64)
    patch_ids = tuple(r[1] for r in rows)
    before_da = np.array([r[2] for r in rows], dtype=np.float64)
    before_db = np.array([r[3] for r in rows], dtype=np.float64)
    rms_before = float(np.sqrt(np.mean(before_da**2 + before_db**2))) if rows else 0.0
    mean_da = float(np.mean(before_da)) if rows else 0.0
    mean_db = float(np.mean(before_db)) if rows else 0.0

    pred_rows: list[tuple[float, str, float, float]] = []
    if candidate is not None and used_ids is not None:
        for ident, res_ab in zip(used_ids, candidate.residual_ab, strict=True):
            ref_lab = reference.labs.get(ident)
            if ref_lab is None:
                continue
            ref_y = float(reference_lab_to_xyz(ref_lab, reference.white_xyz)[1] / reference.white_xyz[1])
            if np.isfinite(ref_y) and np.isfinite(res_ab).all():
                pred_rows.append((ref_y, ident, float(res_ab[0]), float(res_ab[1])))
        pred_rows.sort(key=lambda r: r[0])

    pred_x = np.array([r[0] for r in pred_rows], dtype=np.float64)
    pred_da = np.array([r[2] for r in pred_rows], dtype=np.float64)
    pred_db = np.array([r[3] for r in pred_rows], dtype=np.float64)
    rms_after = float(np.sqrt(np.mean(pred_da**2 + pred_db**2))) if pred_rows else None

    gain_delta_pct: tuple[float, float] | None = None
    if candidate is not None and initial_neutral is not None:
        init_arr = np.asarray(initial_neutral, dtype=np.float64)
        cand_arr = np.asarray(candidate.neutral, dtype=np.float64)
        if np.all(init_arr > 0.0) and np.all(cand_arr > 0.0):
            init_rg = init_arr[1] / init_arr[0]
            init_bg = init_arr[1] / init_arr[2]
            cand_rg = cand_arr[1] / cand_arr[0]
            cand_bg = cand_arr[1] / cand_arr[2]
            gain_delta_pct = (
                float((cand_rg / init_rg - 1.0) * 100.0),
                float((cand_bg / init_bg - 1.0) * 100.0),
            )

    if delta_e_impact is not None and delta_e_impact.get("worsens_global"):
        severity = "not_recommended"
        if delta_e_impact.get("worsens_mean"):
            recommendation = (
                f"No recomendado: el ajuste WB empeora el ΔE00 medio global "
                f"({delta_e_impact['mean_before']:.2f} → {delta_e_impact['mean_after']:.2f} "
                f"en {delta_e_impact['count']} parches)."
            )
        else:
            recommendation = (
                f"No recomendado: mejora media mínima frente a subida del ΔE00 máximo "
                f"(máx. {delta_e_impact['max_before']:.2f} → {delta_e_impact['max_after']:.2f} "
                f"en {delta_e_impact['count']} parches)."
            )
    elif rms_before < 0.5:
        severity = "negligible"
        recommendation = (
            "Desviación despreciable (RMS ΔC*ab < 0.5): "
            "el balance actual ya es prácticamente neutro."
        )
    elif rms_before < 1.5:
        severity = "mild"
        recommendation = (
            "Desviación leve (0.5 ≤ RMS ΔC*ab < 1.5): "
            "corrección fina opcional."
        )
    else:
        severity = "significant"
        recommendation = (
            "Desviación apreciable (RMS ΔC*ab ≥ 1.5): "
            "calibración WB recomendada."
        )

    return {
        "x": x,
        "patch_ids": patch_ids,
        "before_da": before_da,
        "before_db": before_db,
        "mean_da": mean_da,
        "mean_db": mean_db,
        "rms_before": rms_before,
        "pred_x": pred_x,
        "pred_da": pred_da,
        "pred_db": pred_db,
        "rms_after": rms_after,
        "gain_delta_pct": gain_delta_pct,
        "delta_e_impact": delta_e_impact,
        "severity": severity,
        "recommendation": recommendation,
    }


def predict_tone_delta_e_impact(
    measurements: list[tuple[str, dict, dict]],
    reference: LabReference | None,
    *,
    curve: ToneCurve | None,
    gain: float,
) -> dict[str, Any] | None:
    """Predict global CIE ΔE00 change across all reference-matched patches."""
    if reference is None or not np.isfinite(gain) or gain <= 0:
        return None
    before_de: list[float] = []
    gain_de: list[float] = []
    curve_de: list[float] = []
    for ident, _, color in measurements:
        ref_lab = reference.labs.get(ident)
        xyz_raw = color.get("xyz_d50")
        if ref_lab is None or xyz_raw is None:
            continue
        xyz = np.asarray(xyz_raw, dtype=np.float64)
        if xyz.shape != (3,) or not np.isfinite(xyz).all():
            continue
        before_de.append(delta_e_for_xyz(xyz, ref_lab, reference.white_xyz))
        gain_de.append(delta_e_for_xyz(xyz * float(gain), ref_lab, reference.white_xyz))
        if curve is not None:
            xyz_curve = apply_proportional_tail_curve(curve, xyz)
            curve_de.append(delta_e_for_xyz(xyz_curve, ref_lab, reference.white_xyz))
    if not before_de:
        return None
    mean_before = float(np.mean(before_de))
    mean_gain = float(np.mean(gain_de))
    mean_curve = float(np.mean(curve_de)) if curve_de else None
    if mean_curve is not None:
        worsens_global = bool(mean_curve > mean_before + 1e-4)
    else:
        worsens_global = bool(mean_gain > mean_before + 1e-4)
    return {
        "count": len(before_de),
        "mean_before": mean_before,
        "max_before": float(np.max(before_de)),
        "mean_gain": mean_gain,
        "max_gain": float(np.max(gain_de)),
        "mean_curve": mean_curve,
        "max_curve": float(np.max(curve_de)) if curve_de else None,
        "worsens_global": worsens_global,
    }


def tone_calibration_plot_data(
    points: list[dict[str, Any]],
    fit: ExposureDiagnostic,
    curve: ToneCurve | None = None,
    *,
    delta_e_impact: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Compute tonal transfer diagnostic curves (identity, scalar gain, PCHIP)."""
    ordered = sorted(points, key=lambda p: float(p["reference_y"]))
    measured_y = np.array([float(p["measured_y"]) for p in ordered], dtype=np.float64)
    reference_y = np.array([float(p["reference_y"]) for p in ordered], dtype=np.float64)
    patch_ids = tuple(str(p["id"]) for p in ordered)

    ev_shift = float(np.log2(fit.gain))
    gain_pred_y = fit.gain * measured_y
    max_nonlinear = float(np.max(np.abs(gain_pred_y - reference_y))) if ordered else 0.0
    x_min = float(measured_y.min()) if ordered else 0.0
    x_max = float(measured_y.max()) if ordered else 1.0
    ref_min = float(reference_y.min()) if ordered else 0.0
    ref_max = float(reference_y.max()) if ordered else 1.0
    upper_x = max(1.0, x_max * 1.1)
    grid_x = np.linspace(0.0, upper_x, 200, dtype=np.float64)
    identity_y = grid_x.copy()
    gain_y = fit.gain * grid_x

    curve_y: np.ndarray | None = None
    curve_nodes_x: np.ndarray | None = None
    curve_nodes_y: np.ndarray | None = None
    if curve is not None:
        xyz_grid = np.column_stack((grid_x, grid_x, grid_x))
        curve_y = apply_proportional_tail_curve(curve, xyz_grid)[:, 1]
        curve_nodes_x = np.asarray(curve.input_y, dtype=np.float64)
        curve_nodes_y = np.asarray(curve.output_y, dtype=np.float64)

    if delta_e_impact is not None and delta_e_impact.get("worsens_global"):
        severity = "not_recommended"
        if delta_e_impact.get("mean_curve") is not None:
            recommendation = (
                f"No recomendado: la curva empeora el ΔE00 global "
                f"({delta_e_impact['mean_before']:.2f} → {delta_e_impact['mean_curve']:.2f} "
                f"en {delta_e_impact['count']} parches)."
            )
        else:
            recommendation = (
                f"No recomendado: la ganancia escalar empeora el ΔE00 global "
                f"({delta_e_impact['mean_before']:.2f} → {delta_e_impact['mean_gain']:.2f} "
                f"en {delta_e_impact['count']} parches)."
            )
    elif fit.rmse_before < 0.01:
        severity = "negligible"
        recommendation = (
            "Desviación tonal despreciable (RMSE Y < 0.01): "
            "la respuesta ya coincide prácticamente con la referencia."
        )
    elif fit.rmse_after < 0.01 and max_nonlinear < 0.015:
        severity = "exposure_only"
        recommendation = (
            f"Desviación explicada por exposición ({ev_shift:+.2f} EV): "
            "ganancia escalar suficiente; curva no lineal innecesaria."
        )
    else:
        severity = "nonlinear"
        recommendation = (
            f"Diferencia tonal apreciable tras exposición (RMSE={fit.rmse_after:.4g}): "
            "curva PCHIP disponible como ajuste experimental."
        )

    return {
        "measured_y": measured_y,
        "reference_y": reference_y,
        "gain_pred_y": gain_pred_y,
        "patch_ids": patch_ids,
        "gain": float(fit.gain),
        "ev_shift": ev_shift,
        "rmse_before": float(fit.rmse_before),
        "rmse_gain": float(fit.rmse_after),
        "max_nonlinear": max_nonlinear,
        "x_min": x_min,
        "x_max": x_max,
        "ref_min": ref_min,
        "ref_max": ref_max,
        "grid_x": grid_x,
        "identity_y": identity_y,
        "gain_y": gain_y,
        "curve_y": curve_y,
        "curve_nodes_x": curve_nodes_x,
        "curve_nodes_y": curve_nodes_y,
        "delta_e_impact": delta_e_impact,
        "severity": severity,
        "recommendation": recommendation,
    }
