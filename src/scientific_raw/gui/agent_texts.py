"""Localized versions of texts that originate outside the GUI in canonical English.

The core, the headless server and the agent keep English; the window shows the same facts
in the interface language. Each call keeps its literals static for the catalog extractor.
"""

from __future__ import annotations

from typing import Any

from scientific_raw.i18n import tr_ui

_CTX = "AgentTexts"


def task_name(name: str) -> str:
    """Name of a supervised task started by the agent; unknown names are returned unchanged."""
    if name == "Inspecting RAW":
        return tr_ui(_CTX, "agent.task_inspect_raw", "Inspecting RAW")
    if name == "Auditing capture":
        return tr_ui(_CTX, "agent.task_audit_capture", "Auditing capture")
    if name == "Validating calibration":
        return tr_ui(_CTX, "agent.task_validate_cal", "Validating calibration")
    if name == "Measuring point":
        return tr_ui(_CTX, "agent.task_measure_point", "Measuring point")
    if name == "Evaluating chart noise":
        return tr_ui(_CTX, "agent.task_chart_noise", "Evaluating chart noise")
    if name == "Analyzing detail":
        return tr_ui(_CTX, "agent.task_detail", "Analyzing detail")
    if name == "Analyzing LCA":
        return tr_ui(_CTX, "agent.task_lca", "Analyzing LCA")
    if name == "Exporting image":
        return tr_ui(_CTX, "agent.task_export", "Exporting image")
    return name


def white_balance_reset() -> str:
    return tr_ui(
        _CTX,
        "agent.warn_wb_reset_to_camera",
        "White balance changed to 'camera': the chosen source has no neutral of its own.",
    )


def automatic_cal_failed(error: object) -> str:
    return tr_ui(_CTX, "agent.warn_auto_cal", "Automatic CAL: {error}", error=error)


def recommendation(data: dict[str, Any]) -> str:
    """Advice of a WB or tone diagnosis, rebuilt from its severity and figures."""
    severity = data.get("severity")
    impact = data.get("delta_e_impact")
    tone = "ev_shift" in data
    if severity == "not_recommended" and impact is not None:
        if tone and impact.get("mean_curve") is not None:
            return tr_ui(
                _CTX,
                "advice.tone_worse_curve",
                "Not recommended: the curve worsens the global ΔE00 "
                "({before:.2f} → {after:.2f} over {count} patches).",
                before=impact["mean_before"],
                after=impact["mean_curve"],
                count=impact["count"],
            )
        if tone:
            return tr_ui(
                _CTX,
                "advice.tone_worse_gain",
                "Not recommended: the scalar gain worsens the global ΔE00 "
                "({before:.2f} → {after:.2f} over {count} patches).",
                before=impact["mean_before"],
                after=impact["mean_gain"],
                count=impact["count"],
            )
        if impact.get("worsens_mean"):
            return tr_ui(
                _CTX,
                "advice.wb_worse_mean",
                "Not recommended: the WB adjustment worsens the global mean ΔE00 "
                "({before:.2f} → {after:.2f} over {count} patches).",
                before=impact["mean_before"],
                after=impact["mean_after"],
                count=impact["count"],
            )
        return tr_ui(
            _CTX,
            "advice.wb_worse_max",
            "Not recommended: minimal mean improvement against a rise of the maximum ΔE00 "
            "(max. {before:.2f} → {after:.2f} over {count} patches).",
            before=impact["max_before"],
            after=impact["max_after"],
            count=impact["count"],
        )
    if severity == "negligible" and tone:
        return tr_ui(
            _CTX,
            "advice.tone_negligible",
            "Negligible tone deviation (RMSE Y < 0.01): "
            "the response already practically matches the reference.",
        )
    if severity == "negligible":
        return tr_ui(
            _CTX,
            "advice.wb_negligible",
            "Negligible deviation (RMS ΔC*ab < 0.5): "
            "the current balance is already practically neutral.",
        )
    if severity == "mild":
        return tr_ui(
            _CTX,
            "advice.wb_mild",
            "Slight deviation (0.5 ≤ RMS ΔC*ab < 1.5): optional fine correction.",
        )
    if severity == "significant":
        return tr_ui(
            _CTX,
            "advice.wb_significant",
            "Noticeable deviation (RMS ΔC*ab ≥ 1.5): WB calibration recommended.",
        )
    if severity == "exposure_only":
        return tr_ui(
            _CTX,
            "advice.tone_exposure_only",
            "Deviation explained by exposure ({ev:+.2f} EV): "
            "a scalar gain is enough; no non-linear curve needed.",
            ev=data["ev_shift"],
        )
    if severity == "nonlinear":
        return tr_ui(
            _CTX,
            "advice.tone_nonlinear",
            "Noticeable tone difference after exposure (RMSE={rmse:.4g}): "
            "PCHIP curve available as an experimental adjustment.",
            rmse=data["rmse_gain"],
        )
    return str(data.get("recommendation", ""))
