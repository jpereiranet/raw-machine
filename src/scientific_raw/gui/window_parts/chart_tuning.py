"""Main window: WB and tone adjustments from the chart."""

from __future__ import annotations

from dataclasses import asdict

import numpy as np

from scientific_raw.core.errors import ErrorCode, ScientificRawError
from scientific_raw.execution.cancellation import check_cancelled
from scientific_raw.execution.tasks import (
    CHART_TONE,
    CHART_WB,
)
from scientific_raw.gui.window_parts.attributes import WindowAttributes
from scientific_raw.gui.workers import FunctionWorker
from scientific_raw.i18n import (
    tr_ui,
)
from scientific_raw.measurement.plot_data import (
    graph_data,
    predict_tone_delta_e_impact,
    tone_calibration_plot_data,
    wb_calibration_plot_data,
)
from scientific_raw.measurement.tonal import ExposureDiagnostic, fit_perceptual_exposure
from scientific_raw.measurement.tone_chart import estimate_chart_tone
from scientific_raw.measurement.wb_chart import estimate_chart_wb, predict_wb_delta_e_impact
from scientific_raw.workflows.inputs import _resolve_profile_inputs, _resolve_wb_neutral

_CTX = "MainWindow"


class ChartTuningActions(WindowAttributes):
    """Main window: WB and tone adjustments from the chart."""

    def _sync_chart_apply_controls(self) -> None:
        is_standard = self.state.params.mode == "standard"
        need_preview = False
        if not is_standard:
            if self.state.chart_neutral is not None:
                self.state.chart_neutral = None
                self.state.chart_wb_evidence = None
                need_preview = True
            if (
                self.state.chart_tone_nodes is not None
                or self.state.chart_exposure_gain is not None
            ):
                self.state.chart_tone_nodes = None
                self.state.chart_exposure_gain = None
                self.state.chart_tone_evidence = None
                need_preview = True

        wb_applied = self.state.chart_neutral is not None
        tone_applied = (
            self.state.chart_tone_nodes is not None or self.state.chart_exposure_gain is not None
        )
        has_measurement = (
            self._has_chart_measurements
            or self._calibration_inputs is not None
            or (self.state.recipe_authorization is not None and (wb_applied or tone_applied))
        )

        self.color_section.fine_tuning.sync_state(
            has_measurement=has_measurement,
            has_candidate=self._wb_candidate is not None or wb_applied,
            is_applied=wb_applied,
            is_standard=is_standard,
        )
        self.tone_section.fine_tuning.sync_state(
            has_measurement=has_measurement,
            has_candidate=self._tone_candidate is not None or tone_applied,
            is_applied=tone_applied,
            is_standard=is_standard,
        )

        if need_preview:
            self.chart_controls.status.setText(
                tr_ui(
                    _CTX,
                    "chart.strict_disabled",
                    "Calibrated (scientific) mode: chart adjustments disabled (candidates preserved).",
                )
            )
            self.state.preview_requested.emit()
        self.wb_tab.set_applied(wb_applied)
        self.oecf_tab.set_applied(tone_applied)

    def _notify_strict_apply_blocked(self) -> None:
        msg = tr_ui(
            _CTX,
            "chart.strict_blocked",
            "Calibrated (scientific) mode active: switch Mode to «Fine Tuning» in 1. Input & Calibration to apply.",
        )
        self.chart_controls.status.setText(msg)
        self.statusBar().showMessage(msg)
        self._warning(msg)

    def _drop_chart_wb(self) -> None:
        self._drop_chart_tone()
        had_applied = self.state.chart_neutral is not None
        self._wb_candidate = None
        self._wb_evidence = None
        self._wb_baseline_measurements = None
        self.state.chart_neutral = None
        self.state.chart_wb_evidence = None
        self._sync_chart_apply_controls()
        self.wb_tab.clear_plot()
        if had_applied:
            self.state.preview_requested.emit()

    def _reset_chart_wb(self) -> None:
        had_applied = self.state.chart_neutral is not None
        self._drop_chart_wb()
        if not had_applied and self._has_chart_measurements and self._latest_preview is not None:
            self._start_chart_measurement(switch_tab=False)

    def _apply_chart_wb(self, checked: bool) -> None:
        if checked and (
            self._wb_candidate is None
            or self._wb_evidence is None
            or self.state.params.mode != "standard"
        ):
            self._sync_chart_apply_controls()
            self.chart_controls.status.setText(
                tr_ui(
                    _CTX,
                    "chart.wb.require_candidate",
                    "Chart WB requires a candidate and Fine Tuning mode",
                )
            )
            return
        self._drop_chart_tone()
        self.state.chart_neutral = self._wb_candidate if checked else None
        self.state.chart_wb_evidence = self._wb_evidence if checked else None
        self._sync_chart_apply_controls()
        self.state.preview_requested.emit()

    def _drop_chart_tone(self) -> None:
        had_applied = (
            self.state.chart_tone_nodes is not None or self.state.chart_exposure_gain is not None
        )
        self._tone_candidate = None
        self._tone_evidence = None
        self._tone_baseline_points = None
        self.state.chart_tone_nodes = None
        self.state.chart_exposure_gain = None
        self.state.chart_tone_evidence = None
        self._sync_chart_apply_controls()
        self.oecf_tab.clear_plot()
        if had_applied:
            self.state.preview_requested.emit()

    def _reset_chart_tone(self) -> None:
        had_applied = (
            self.state.chart_tone_nodes is not None or self.state.chart_exposure_gain is not None
        )
        self._drop_chart_tone()
        if not had_applied and self._has_chart_measurements and self._latest_preview is not None:
            self._start_chart_measurement(switch_tab=False)

    def _apply_chart_tone(self, checked: bool) -> None:
        if checked and (
            self._tone_candidate is None
            or self._tone_evidence is None
            or self.state.params.mode != "standard"
        ):
            self._sync_chart_apply_controls()
            self.chart_controls.status.setText(
                tr_ui(
                    _CTX,
                    "chart.tone.require_candidate",
                    "Tone curve or gain requires a candidate and Fine Tuning mode",
                )
            )
            return
        if not checked:
            self.state.chart_tone_nodes = None
            self.state.chart_exposure_gain = None
            self.state.chart_tone_evidence = None
        elif isinstance(self._tone_candidate, ExposureDiagnostic):
            self.state.params.apply_tone_curve = False
            self.state.chart_tone_nodes = None
            self.state.chart_exposure_gain = float(self._tone_candidate.gain)
            self.state.chart_tone_evidence = self._tone_evidence
        else:
            self.state.params.apply_tone_curve = False
            self.state.chart_exposure_gain = None
            self.state.chart_tone_nodes = (
                self._tone_candidate.input_y,
                self._tone_candidate.output_y,
            )
            self.state.chart_tone_evidence = self._tone_evidence
        self.tone_section.sync_from_state()
        self._sync_chart_apply_controls()
        self.state.preview_requested.emit()

    def _start_chart_diagnostic(self, kind: str, *, origin: str = "gui") -> str | None:
        """Run chart fitting on a worker; Qt widgets are only touched here and in the callback."""
        inputs = self._calibration_inputs
        frame = self.preview_service._cached_frame
        insp = self.preview_service._cached_insp
        pattern = self.preview_service._cached_pattern
        if inputs is None or frame is None or insp is None or pattern is None:
            (self._diagnose_wb if kind == "wb" else self._diagnose_tonal)()
            return
        _, reference, sequence = inputs
        if reference is None or not sequence:
            (self._diagnose_wb if kind == "wb" else self._diagnose_tonal)()
            return
        if (kind == "wb" and self.state.chart_neutral is not None) or (
            kind == "tone"
            and (
                self.state.chart_tone_nodes is not None
                or self.state.chart_exposure_gain is not None
            )
        ):
            (self._diagnose_wb if kind == "wb" else self._diagnose_tonal)()
            return
        task_name = (
            tr_ui(_CTX, "chart.diag.task_wb", "Calculating white balance")
            if kind == "wb"
            else tr_ui(_CTX, "chart.diag.task_tone", "Calculating tone")
        )
        task_id = self.state.tasks.begin(
            task_name, origin=origin, kind=CHART_WB if kind == "wb" else CHART_TONE
        )
        if task_id is None:
            self.state.warning_occurred.emit(
                tr_ui(
                    _CTX,
                    "chart.diag.msg_task_busy",
                    "Another task is in progress; wait for it to finish.",
                )
            )
            return
        if kind == "wb":
            self._wb_candidate = None
            self._wb_evidence = None
        else:
            self._tone_candidate = None
            self._tone_evidence = None
        self._sync_chart_apply_controls()
        self._show_task(task_id, f"{task_name}…")
        raw_path = self.state.raw_path
        manifest_path, profile_path = self.state.manifest_path, self.state.profile_path
        wb_mode = self.state.params.wb_mode
        color_source = self.state.engine_color_source()
        exposure = self.state.params.exposure_ev
        neutral_override = self.state.chart_neutral
        patches = tuple(self._chart_patches)
        generation, parameters = self._preview_generation, asdict(self.state.params)

        def calculate() -> tuple:
            try:
                if exposure != 0:
                    raise ValueError("set preview exposure to 0 EV before diagnostics")
                if (
                    frame.sensor.black_level_per_plane is None
                    or frame.sensor.white_level_per_plane is None
                ):
                    raise ValueError("missing per-plane RAW levels")
                manifest, manifest_sha, profile, _ = _resolve_profile_inputs(
                    manifest_path,
                    profile_path,
                    sensor=frame.sensor,
                    mode="standard",
                    color_source=color_source,
                )
                if profile is None:
                    raise ValueError("missing camera profile")
                initial = neutral_override if kind == "tone" else None
                if initial is None:
                    initial = _resolve_wb_neutral(
                        wb_mode,
                        manifest=manifest,
                        profile=profile,
                        camera_whitebalance=insp.camera_whitebalance,
                    )
                if initial is None:
                    initial = profile.effective_camera_neutral
                if initial is None:
                    raise ValueError("missing explicit effective neutral")
                check_cancelled()
                masks = frame.buffer.masks
                invalid = masks.invalid if masks is not None else None
                saturated = masks.saturated if masks is not None else None
                if kind == "tone":
                    value = estimate_chart_tone(
                        frame.buffer.data,
                        pattern,
                        patches,
                        sequence,
                        reference,
                        profile,
                        initial,
                        frame.sensor.black_level_per_plane,
                        frame.sensor.white_level_per_plane,
                        already_linear=True,
                        invalid_mask=invalid,
                        saturated_mask=saturated,
                    )
                else:
                    ratios = np.asarray(initial, dtype=np.float64)[[0, 2]] / initial[1]
                    lower, upper = tuple(ratios / 10), tuple(ratios * 10)
                    candidate, used, rejected = estimate_chart_wb(
                        frame.buffer.data,
                        pattern,
                        patches,
                        sequence,
                        reference,
                        profile,
                        initial,
                        frame.sensor.black_level_per_plane,
                        frame.sensor.white_level_per_plane,
                        already_linear=True,
                        lower_ratios=lower,
                        upper_ratios=upper,
                        invalid_mask=invalid,
                        saturated_mask=saturated,
                    )
                    check_cancelled()
                    impact = predict_wb_delta_e_impact(
                        frame.buffer.data,
                        pattern,
                        patches,
                        reference,
                        profile,
                        initial,
                        candidate.neutral,
                        frame.sensor.black_level_per_plane,
                        frame.sensor.white_level_per_plane,
                        already_linear=True,
                        invalid_mask=invalid,
                        saturated_mask=saturated,
                    )
                    value = (candidate, used, rejected, impact)
                check_cancelled()
                return (manifest_sha, profile.profile_sha256, value, None)
            except (
                ScientificRawError,
                OSError,
                ValueError,
                TypeError,
                KeyError,
                np.linalg.LinAlgError,
            ) as exc:
                if isinstance(exc, ScientificRawError) and exc.code == ErrorCode.CANCELLED:
                    raise
                return (None, None, None, exc)

        worker = FunctionWorker(calculate, signals_parent=self)

        def ready(computed: tuple) -> None:
            if (
                self._closed
                or self.state.raw_path != raw_path
                or self._calibration_inputs is not inputs
                or self._preview_generation != generation
                or asdict(self.state.params) != parameters
                or self.state.chart_neutral != neutral_override
                or self.state.manifest_path != manifest_path
                or self.state.profile_path != profile_path
                or tuple(map(id, self._chart_patches)) != tuple(map(id, patches))
            ):
                self._finish_task(
                    task_id, tr_ui(_CTX, "task.discarded", "Result discarded: session changed")
                )
                return
            try:
                (self._diagnose_wb if kind == "wb" else self._diagnose_tonal)(_computed=computed)
            except Exception as exc:
                self._finish_task(task_id, str(exc))
                self.state.error_occurred.emit(str(exc))
                return
            candidate = self._wb_candidate if kind == "wb" else self._tone_candidate
            error = (
                str(computed[3])
                if computed[3]
                else (
                    tr_ui(
                        _CTX, "diag.no_valid_candidate", "Diagnostics returned no valid candidate"
                    )
                    if candidate is None
                    else None
                )
            )
            self._finish_task(task_id, error)

        worker.signals.finished.connect(ready)
        worker.signals.error.connect(
            lambda message: (
                self._finish_task(
                    task_id,
                    message.splitlines()[0],
                    status="cancelled" if worker.cancelled else None,
                ),
                self.state.error_occurred.emit(message),
            )
        )
        self._submit_task_worker(worker, task_id)
        return task_id

    def _diagnose_tonal(self, *, _computed: tuple | None = None) -> None:
        if self.state.chart_tone_nodes is not None or self.state.chart_exposure_gain is not None:
            self.chart_controls.status.setText(
                tr_ui(
                    _CTX,
                    "diag.tone.disable_first",
                    "Disable tone adjustment and re-measure before recalculating",
                )
            )
            return
        if self._calibration_inputs is None:
            if (
                self._has_chart_measurements
                and self._latest_preview is None
                and self.state.raw_path is not None
            ):
                self.chart_controls.status.setText(
                    tr_ui(
                        _CTX,
                        "diag.wait_preview",
                        "Updating preview; wait for it to finish before diagnosing",
                    )
                )
            else:
                self.chart_controls.status.setText(
                    tr_ui(
                        _CTX,
                        "diag.measure_first",
                        "First measure the chart with a compatible profile and reference",
                    )
                )
            return
        measurements, reference, sequence = self._calibration_inputs
        if reference is None or not sequence:
            self.chart_controls.status.setText(
                tr_ui(
                    _CTX,
                    "diag.tone.unavailable_ref",
                    "Tone diagnostics unavailable: missing reference or neutral sequence",
                )
            )
            return
        tone_model = self.tone_section.chart_model()
        frame = self.preview_service._cached_frame
        insp = self.preview_service._cached_insp
        pattern = self.preview_service._cached_pattern
        curve = None
        points: list[dict] = []
        fit = None
        fallback_reason: str | None = None
        try:
            if self.state.params.exposure_ev != 0:
                raise ValueError("set preview exposure to 0 EV before computing the curve")
            if (
                frame is None
                or insp is None
                or pattern is None
                or frame.sensor.black_level_per_plane is None
                or frame.sensor.white_level_per_plane is None
            ):
                raise ValueError("missing per-plane RAW levels")
            if _computed is not None and _computed[3] is not None:
                raise _computed[3]
            manifest, manifest_sha, profile, _ = _resolve_profile_inputs(
                self.state.manifest_path,
                self.state.profile_path,
                sensor=frame.sensor,
                mode="standard",
                color_source=self.state.engine_color_source(),
            )
            if profile is None:
                raise ValueError("missing camera profile")
            if _computed is not None and (
                manifest_sha != _computed[0] or profile.profile_sha256 != _computed[1]
            ):
                raise ValueError("profile or manifest changed during diagnostics")
            active_neutral = self.state.chart_neutral
            if active_neutral is None:
                active_neutral = _resolve_wb_neutral(
                    self.state.params.wb_mode,
                    manifest=manifest,
                    profile=profile,
                    camera_whitebalance=insp.camera_whitebalance,
                )
            if active_neutral is None:
                active_neutral = profile.effective_camera_neutral
            if active_neutral is None:
                raise ValueError("missing explicit effective neutral")

            masks = frame.buffer.masks
            invalid = masks.invalid if masks is not None else None
            saturated = masks.saturated if masks is not None else None
            fit, curve, points, used, rejected, curve_error = (
                _computed[2]
                if _computed is not None
                else estimate_chart_tone(
                    frame.buffer.data,
                    pattern,
                    self._chart_patches,
                    sequence,
                    reference,
                    profile,
                    active_neutral,
                    frame.sensor.black_level_per_plane,
                    frame.sensor.white_level_per_plane,
                    already_linear=True,
                    invalid_mask=invalid,
                    saturated_mask=saturated,
                )
            )
            if tone_model == "scalar_gain":
                curve = None
            message = tr_ui(
                _CTX,
                "diag.tone.summary",
                "Tone diagnostics (CFA float64, L* cauchy): gain {gain}; "
                "RMSE Y {rmse_before} → {rmse_after}; "
                "{used_count} patches used, {rejected_count} excluded. "
                "Not applied; saturation excluded and final render unverified.",
            ).format(
                gain=f"{fit.gain:.6g}",
                rmse_before=f"{fit.rmse_before:.6g}",
                rmse_after=f"{fit.rmse_after:.6g}",
                used_count=len(used),
                rejected_count=len(rejected),
            )
            apply_hint = (
                tr_ui(
                    _CTX,
                    "diag.tone.hint_calibrated",
                    "enable «Apply Tone» in Fine Tuning mode.",
                )
                if self.state.params.mode == "standard"
                else tr_ui(
                    _CTX,
                    "diag.hint_switch_mode",
                    "switch Mode to «Fine Tuning» in 1. Input & Calibration to apply.",
                )
            )
            if tone_model == "scalar_gain":
                evidence = self._chart_evidence(list(used))
                if (
                    _computed is not None
                    and (evidence["manifest_sha256"], evidence["profile_sha256"]) != _computed[:2]
                ):
                    raise ValueError("profile or manifest changed during diagnostics")
                evidence["model"] = "scalar_gain"
                evidence["gain_method"] = "perceptual_l_star_cauchy"
                evidence["loss"] = "cauchy"
                evidence["f_scale"] = 1.0
                evidence["gain"] = float(fit.gain)
                evidence["wb_mode"] = self.state.params.wb_mode
                evidence["camera_neutral_override"] = (
                    list(self.state.chart_neutral) if self.state.chart_neutral else None
                )
                evidence["excluded"] = rejected
                evidence["radiometry_domain"] = "float64_cfa_dcp"
                self._tone_candidate = fit
                self._tone_evidence = evidence
                self._sync_chart_apply_controls()
                message += " " + tr_ui(
                    _CTX,
                    "diag.tone.scalar_note",
                    "Selected model: scalar gain ({gain}×); {hint} Linear RAW assumed and "
                    "final demosaicing unverified.",
                ).format(gain=f"{fit.gain:.6g}", hint=apply_hint)
            elif curve is not None:
                evidence = self._chart_evidence(list(used))
                if (
                    _computed is not None
                    and (evidence["manifest_sha256"], evidence["profile_sha256"]) != _computed[:2]
                ):
                    raise ValueError("profile or manifest changed during diagnostics")
                evidence["model"] = "pchip"
                evidence["nodes"] = [list(curve.input_y), list(curve.output_y)]
                evidence["extrapolation"] = "proportional_endpoints"
                evidence["wb_mode"] = self.state.params.wb_mode
                evidence["camera_neutral_override"] = (
                    list(self.state.chart_neutral) if self.state.chart_neutral else None
                )
                evidence["excluded"] = rejected
                evidence["radiometry_domain"] = "float64_cfa_dcp"
                self._tone_candidate = curve
                self._tone_evidence = evidence
                self._sync_chart_apply_controls()
                message += " " + tr_ui(
                    _CTX,
                    "diag.tone.curve_note",
                    "Candidate curve: {levels} levels, measured range [{y0}, {y1}]; explicit "
                    "proportional extrapolation; {hint} Linear RAW assumed and final "
                    "demosaicing unverified.",
                ).format(
                    levels=len(curve.input_y),
                    y0=f"{curve.input_y[0]:.6g}",
                    y1=f"{curve.input_y[-1]:.6g}",
                    hint=apply_hint,
                )
            else:
                message += " " + tr_ui(
                    _CTX,
                    "diag.tone.curve_unavailable",
                    "Candidate curve unavailable: {reason}.",
                ).format(reason=curve_error)
        except (OSError, ValueError, KeyError, ScientificRawError) as exc:
            fallback_reason = str(exc)

        if fit is None:
            _, points = graph_data(measurements, reference, sequence)
            try:
                fit = fit_perceptual_exposure(
                    [p["measured_y"] for p in points], [p["reference_y"] for p in points]
                )
            except ValueError as exc:
                detail = fallback_reason or str(exc)
                self.chart_controls.status.setText(
                    tr_ui(
                        _CTX,
                        "diag.tone.unavailable_detail",
                        "Tone diagnostics unavailable: {detail}",
                    ).format(detail=detail)
                )
                return
            message = tr_ui(
                _CTX,
                "diag.tone.provisional",
                "Provisional tone diagnostics: gain {gain}; RMSE Y {rmse_before} → "
                "{rmse_after}; {count} patches. Not applied; saturation and final render "
                "unverified. Candidate curve unavailable: {reason}.",
            ).format(
                gain=f"{fit.gain:.6g}",
                rmse_before=f"{fit.rmse_before:.6g}",
                rmse_after=f"{fit.rmse_after:.6g}",
                count=fit.count,
                reason=fallback_reason,
            )

        if self._tone_baseline_points is None:
            self._tone_baseline_points = points
        de_impact = predict_tone_delta_e_impact(
            measurements,
            reference,
            curve=curve,
            gain=fit.gain,
        )
        if de_impact is not None and de_impact.get("worsens_global"):
            pred_val = (
                de_impact["mean_curve"]
                if de_impact.get("mean_curve") is not None
                else de_impact["mean_gain"]
            )
            message += " " + tr_ui(
                _CTX,
                "chart.diag.tone_predicted_worse",
                "Not recommended: it worsens the predicted global ΔE00 "
                "({before:.3f} → {after:.3f} over {count} patches).",
                before=de_impact["mean_before"],
                after=pred_val,
                count=de_impact["count"],
            )
        tone_data = tone_calibration_plot_data(
            points,
            fit,
            curve=curve,
            delta_e_impact=de_impact,
        )
        self.oecf_tab.show_diagnosis(
            tone_data,
            message,
            applied=(
                self.state.chart_tone_nodes is not None
                or self.state.chart_exposure_gain is not None
            ),
        )
        self.preview_tabs.setCurrentWidget(self.oecf_tab)

    def _diagnose_wb(self, *, _computed: tuple | None = None) -> None:
        if self.state.chart_neutral is not None:
            self.chart_controls.status.setText(
                tr_ui(
                    _CTX,
                    "diag.wb.disable_first",
                    "Disable candidate WB and re-measure before recalculating",
                )
            )
            return
        if self._calibration_inputs is None:
            if (
                self._has_chart_measurements
                and self._latest_preview is None
                and self.state.raw_path is not None
            ):
                self.chart_controls.status.setText(
                    tr_ui(
                        _CTX,
                        "diag.wait_preview",
                        "Updating preview; wait for it to finish before diagnosing",
                    )
                )
            else:
                self.chart_controls.status.setText(
                    tr_ui(
                        _CTX,
                        "diag.measure_first",
                        "First measure the chart with a compatible profile and reference",
                    )
                )
            return
        measurements, reference, sequence = self._calibration_inputs
        if reference is None or not sequence:
            self.chart_controls.status.setText(
                tr_ui(
                    _CTX,
                    "diag.wb.unavailable_ref",
                    "WB unavailable: missing reference or neutral sequence",
                )
            )
            return
        by_id = {ident: color for ident, _, color in measurements}
        residuals = [
            by_id[ident]["lab"][1:] - reference.labs[ident][1:]
            for ident in sequence
            if ident in by_id and ident in reference.labs and by_id[ident].get("lab") is not None
        ]
        if len(residuals) < 2:
            self.chart_controls.status.setText(
                tr_ui(
                    _CTX,
                    "diag.wb.need_two_patches",
                    "WB unavailable: at least two matched neutral patches are required",
                )
            )
            return
        import numpy as np

        mean = np.mean(residuals, axis=0)
        summary = (
            tr_ui(
                _CTX,
                "diag.wb.provisional",
                "Provisional WB diagnostics: mean Δa* {da}, mean Δb* {db}; {count} patches.",
            ).format(da=f"{mean[0]:.4g}", db=f"{mean[1]:.4g}", count=len(residuals))
            + " "
        )
        candidate = None
        used = None
        initial = None
        wb_de_impact = None
        try:
            if self.state.params.exposure_ev != 0:
                raise ValueError("set preview exposure to 0 EV before computing WB")
            frame = self.preview_service._cached_frame
            insp = self.preview_service._cached_insp
            pattern = self.preview_service._cached_pattern
            if (
                frame is None
                or insp is None
                or pattern is None
                or frame.sensor.black_level_per_plane is None
                or frame.sensor.white_level_per_plane is None
            ):
                raise ValueError("missing RAW, CFA phase, or per-plane levels")
            if _computed is not None and _computed[3] is not None:
                raise _computed[3]
            manifest, manifest_sha, profile, _ = _resolve_profile_inputs(
                self.state.manifest_path,
                self.state.profile_path,
                sensor=frame.sensor,
                mode="standard",
                color_source=self.state.engine_color_source(),
            )
            if profile is None:
                raise ValueError("missing camera profile")
            if _computed is not None and (
                manifest_sha != _computed[0] or profile.profile_sha256 != _computed[1]
            ):
                raise ValueError("profile or manifest changed during diagnostics")
            initial = _resolve_wb_neutral(
                self.state.params.wb_mode,
                manifest=manifest,
                profile=profile,
                camera_whitebalance=insp.camera_whitebalance,
            )
            if initial is None:
                initial = profile.effective_camera_neutral
            if initial is None:
                raise ValueError("missing explicit effective neutral")
            ratios = np.asarray(initial, dtype=np.float64)[[0, 2]] / initial[1]
            lower, upper = tuple(ratios / 10), tuple(ratios * 10)
            invalid = frame.buffer.masks.invalid if frame.buffer.masks is not None else None
            saturated = frame.buffer.masks.saturated if frame.buffer.masks is not None else None
            candidate, used, rejected = (
                _computed[2][:3]
                if _computed is not None
                else estimate_chart_wb(
                    frame.buffer.data,
                    pattern,
                    self._chart_patches,
                    sequence,
                    reference,
                    profile,
                    initial,
                    frame.sensor.black_level_per_plane,
                    frame.sensor.white_level_per_plane,
                    already_linear=True,
                    lower_ratios=lower,
                    upper_ratios=upper,
                    invalid_mask=invalid,
                    saturated_mask=saturated,
                )
            )
            wb_de_impact = (
                _computed[2][3]
                if _computed is not None
                else predict_wb_delta_e_impact(
                    frame.buffer.data,
                    pattern,
                    self._chart_patches,
                    reference,
                    profile,
                    initial,
                    candidate.neutral,
                    frame.sensor.black_level_per_plane,
                    frame.sensor.white_level_per_plane,
                    already_linear=True,
                    invalid_mask=invalid,
                    saturated_mask=saturated,
                )
            )
            evidence = self._chart_evidence(list(used))
            if (
                _computed is not None
                and (evidence["manifest_sha256"], evidence["profile_sha256"]) != _computed[:2]
            ):
                raise ValueError("profile or manifest changed during diagnostics")
            evidence["neutral"] = list(candidate.neutral)
            evidence["initial_neutral"] = list(initial)
            evidence["excluded"] = rejected
            evidence["ratio_bounds"] = [list(lower), list(upper)]
            evidence["weight_policy"] = "luminance_taper_y_lt_0.18_min_0.1"
            evidence["loss"] = "soft_l1"
            evidence["f_scale"] = 1.0
            if candidate.weights is not None:
                evidence["weights"] = {
                    ident: float(w) for ident, w in zip(used, candidate.weights, strict=True)
                }
            self._wb_candidate = candidate.neutral
            self._wb_evidence = evidence
            self._sync_chart_apply_controls()
            apply_hint = (
                tr_ui(
                    _CTX,
                    "diag.wb.hint_calibrated",
                    "enable «Apply WB» to apply in Fine Tuning mode.",
                )
                if self.state.params.mode == "standard"
                else tr_ui(
                    _CTX,
                    "diag.hint_switch_mode",
                    "switch Mode to «Fine Tuning» in 1. Input & Calibration to apply.",
                )
            )
            summary += tr_ui(
                _CTX,
                "diag.wb.candidate_note",
                "Candidate neutral {neutral}; {used_count} patches used, {rejected_count} excluded; "
                "search bounds 0.1×–10× initial neutral; robust soft_l1 loss and tapered weight "
                "in shadows (Y<0.18). Assumes linear RAW and scalar black level, unverified; "
                "{hint} Not validated with final demosaicing.",
            ).format(
                neutral=candidate.neutral,
                used_count=len(used),
                rejected_count=len(rejected),
                hint=apply_hint,
            )
            if wb_de_impact is not None and wb_de_impact.get("worsens_global"):
                summary += " " + tr_ui(
                    _CTX,
                    "diag.wb.not_recommended",
                    "Not recommended: global ΔE00 {mean_before} → {mean_after} "
                    "(max {max_before} → {max_after} across {count} patches).",
                ).format(
                    mean_before=f"{wb_de_impact['mean_before']:.3f}",
                    mean_after=f"{wb_de_impact['mean_after']:.3f}",
                    max_before=f"{wb_de_impact['max_before']:.3f}",
                    max_after=f"{wb_de_impact['max_after']:.3f}",
                    count=wb_de_impact["count"],
                )
        except (ScientificRawError, OSError, ValueError, TypeError, np.linalg.LinAlgError) as exc:
            candidate = None
            used = None
            wb_de_impact = None
            summary += tr_ui(
                _CTX,
                "diag.wb.unavailable_reason",
                "WB candidate unavailable: {exc}. Not applied.",
            ).format(exc=exc)
        if self._wb_baseline_measurements is None:
            self._wb_baseline_measurements = measurements
        wb_data = wb_calibration_plot_data(
            measurements,
            reference,
            sequence,
            used_ids=used,
            initial_neutral=tuple(float(v) for v in initial) if initial is not None else None,
            candidate=candidate,
            delta_e_impact=wb_de_impact,
        )
        self.wb_tab.show_diagnosis(wb_data, summary, applied=self.state.chart_neutral is not None)
        self.preview_tabs.setCurrentWidget(self.wb_tab)
