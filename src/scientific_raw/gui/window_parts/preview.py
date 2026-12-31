"""Main window: fast preview, HFP and point samples."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
from PySide6.QtWidgets import (
    QMessageBox,
)

from scientific_raw.core.crop import FRAMING_PARAMETERS, crop_from_parameters
from scientific_raw.core.framing import Framing, capture_framing
from scientific_raw.execution.device import (
    compute_device,
)
from scientific_raw.execution.tasks import (
    PREVIEW,
)
from scientific_raw.gui.hfp_service import capture_hfp_request, render_hfp_with_fallback
from scientific_raw.gui.preview_service import (
    PreviewResult,
    kept_statistics,
    render_stored_preview,
)
from scientific_raw.gui.state import (
    lens_options_from_parameters,
    manual_lca_request,
)
from scientific_raw.gui.window_parts.attributes import WindowAttributes
from scientific_raw.gui.workers import CANCELLED_PREFIX, FunctionWorker
from scientific_raw.i18n import (
    tr_ui,
)
from scientific_raw.measurement.chart_geometry import (
    PatchRegion,
)
from scientific_raw.measurement.color_readings import preview_patch_color
from scientific_raw.measurement.regions import Region
from scientific_raw.optics.source_status import lens_source_status

_CTX = "MainWindow"


class PreviewActions(WindowAttributes):
    """Main window: fast preview, HFP and point samples."""

    def _frame_views(self, report: object) -> None:
        """Show every image of the loaded capture upright; measurements stay on the sensor."""
        framing = capture_framing(report, self.state.params.rotate_quarter_turns)
        if framing != self.preview_canvas.framing:
            # The image on screen is of the previous capture: do not show it turned.
            self.preview_canvas.clear_image()
        self._frame_canvases(framing)  # the HFP canvas follows its own result

    def _frame_canvases(self, framing: Framing) -> None:
        state = self.state
        crop = crop_from_parameters(state.params)
        self.detail_tab.canvas.set_framing(framing)  # the analysis keeps the whole image
        self.preview_canvas.set_framing(framing)
        self.preview_canvas.set_crop(
            crop,
            state.sensor_size(),
            editing=state.crop_editing,
            ratio_key=state.crop_ratio_key,
        )
        if self.loupe_dialog is not None:
            self.loupe_dialog.set_framing(framing)
            self.loupe_dialog.set_crop(crop)
        for shortcut in self.crop_shortcuts:
            shortcut.setEnabled(state.crop_editing)

    def _apply_framing_parameters(self) -> None:
        """Crop and turn every view again; no image is developed or measured for it."""
        params = self.state.params
        self._frame_canvases(capture_framing(self.state.inspection, params.rotate_quarter_turns))
        if self.state.crop_editing:
            self.preview_tabs.setCurrentIndex(0)
        inspection = self.state.inspection
        if (
            self._hfp_result is not None
            and inspection is not None
            and self._hfp_result.metadata.get("capture_sha256") == inspection.file_sha256
        ):
            self._show_hfp_framing(self._hfp_result.metadata)
            crop = crop_from_parameters(params)
            if self._hfp_result.metadata.get("crop") != (None if crop is None else list(crop)):
                self._invalidate_hfp()  # its histogram counts another part of the image
        self._show_preview_statistics()
        framing_now = {name: getattr(params, name) for name in FRAMING_PARAMETERS}
        if any(self._logged_params.get(name) != value for name, value in framing_now.items()):
            if not self.state.crop_editing:
                self._log_params()

    def _show_hfp_framing(self, meta: dict[str, Any]) -> None:
        """Turn the HFP image, kept in sensor orientation, and report its size as shown."""
        framing = Framing.from_capture(meta.get("orientation_flip_code")).turned(
            self.state.params.rotate_quarter_turns
        )
        crop = crop_from_parameters(self.state.params)
        self.hfp_canvas.set_framing(framing)
        self.hfp_canvas.set_crop(crop, (meta["width"], meta["height"]))
        shown_width, shown_height = (
            round(v) for v in framing.cropped(crop).output_size(meta["width"], meta["height"])
        )
        self.hfp_zoom.set_status_text(
            tr_ui(
                _CTX,
                "hfp.zoom.status",
                "High quality: {width}×{height} px · {demosaicing} · {precision} · "
                "{working_space} · assumed sRGB display",
            ).format(
                width=shown_width,
                height=shown_height,
                demosaicing=meta["demosaicing"],
                precision=meta["precision"],
                working_space=meta["working_space"],
            )
        )

    def _invalidate_hfp(self, *_args: object) -> None:
        self._hfp_revision += 1
        if self._hfp_result is not None:
            self._hfp_stale = True
            self.histogram.hfp_button.setText(tr_ui(_CTX, "hfp.button.stale", "HFP (stale)"))
            self.hfp_canvas.set_sample_text(
                tr_ui(
                    _CTX,
                    "hfp.canvas.stale",
                    "Stale preview\nSettings changed. Generate a new High-Fidelity Preview.",
                )
            )

    def _hfp_tab_changed(self, _index: int) -> None:
        active = self.preview_tabs.currentWidget() is self.hfp_tab
        if active and self._hfp_result is not None:
            self.histogram.set_hfp_histogram(self._hfp_result.histogram, select=True)
        elif not active:
            self.histogram.hfp_button.setChecked(False)
        for control in (
            self.chart_controls.place_button,
            self.chart_controls.auto_button,
            self.chart_controls.orientation_combo,
            self.chart_controls.sample_button,
            self.chart_controls.measure_button,
        ):
            control.setEnabled(not active)

    def _start_hfp(self) -> None:
        if self._hfp_running:
            return
        try:
            request = capture_hfp_request(self.state)
        except ValueError as exc:
            self.state.warning_occurred.emit(str(exc))
            if self.isVisible():
                QMessageBox.warning(self, "High-Fidelity Preview", str(exc))
            return
        task_id = self.state.tasks.begin(
            tr_ui(_CTX, "hfp.task.name", "Generating High-Fidelity Preview")
        )
        if task_id is None:
            self.state.warning_occurred.emit(
                self._with_active_task(
                    tr_ui(
                        _CTX, "task.busy", "Another task is running; please wait until it finishes."
                    )
                )
            )
            return
        self._show_task(
            task_id, tr_ui(_CTX, "hfp.task.progress", "Generating High-Fidelity Preview…")
        )
        if self.preview_tabs.indexOf(self.hfp_tab) < 0:
            self.preview_tabs.insertTab(1, self.hfp_tab, "HFP")
        self.preview_tabs.setCurrentWidget(self.hfp_tab)
        self._hfp_running = True
        self._hfp_error_message = None
        self._hfp_diagnostic = None
        self.chart_controls.hfp_button.setEnabled(False)
        revision = self._hfp_revision
        self.hfp_zoom.set_status_text(
            tr_ui(_CTX, "hfp.status.generating", "Generating High-Fidelity Preview…")
        )
        worker = FunctionWorker(
            render_hfp_with_fallback, request, self.state.scratch, signals_parent=self
        )
        self._track_task_worker(worker, task_id)
        worker.signals.finished.connect(lambda result: self._hfp_ready(revision, result))
        worker.signals.error.connect(self._hfp_error)
        self._submit_task_worker(worker, task_id)

    def _hfp_ready(self, revision: int, result: object) -> None:
        if self._closed:
            return
        if isinstance(result, dict):
            self._hfp_running = False
            self.chart_controls.hfp_button.setEnabled(True)
            self._hfp_diagnostic = result
            self._hfp_error_message = result["message"]
            self._hfp_stale = self._hfp_result is not None
            if self._hfp_stale:
                self.histogram.hfp_button.setText(tr_ui(_CTX, "hfp.button.stale", "HFP (stale)"))
                self.hfp_canvas.set_sample_text(
                    tr_ui(
                        _CTX,
                        "hfp.canvas.not_generated",
                        "Stale preview\nNew HFP has not been generated.",
                    )
                )
            reasons = "; ".join(
                c["reason"] for c in result["checks"] if c["status"] == "incompatible"
            )
            self.preview_tabs.setCurrentIndex(0)
            self.state.warning_occurred.emit(f"{result['message']} {reasons} {result['action']}")
            return
        self._hfp_running = False
        self.chart_controls.hfp_button.setEnabled(True)
        self._hfp_result = result
        self._hfp_stale = revision != self._hfp_revision
        self.histogram.hfp_button.setText(
            tr_ui(_CTX, "hfp.button.stale", "HFP (stale)") if self._hfp_stale else "HFP"
        )
        self.histogram.set_hfp_histogram(
            result.histogram, select=self.preview_tabs.currentWidget() is self.hfp_tab
        )
        meta = result.metadata
        self._show_hfp_framing(meta)
        self.hfp_canvas.set_image(result.image)
        self.hfp_canvas.set_sample_text(
            tr_ui(
                _CTX,
                "hfp.canvas.stale",
                "Stale preview\nSettings changed. Generate a new High-Fidelity Preview.",
            )
            if self._hfp_stale
            else ""
        )
        for warning in meta["warnings"]:
            self.state.warning_occurred.emit(warning)

    def _hfp_error(self, message: str) -> None:
        self._hfp_running = False
        self._hfp_error_message = message.splitlines()[0]
        self.chart_controls.hfp_button.setEnabled(True)
        self.state.error_occurred.emit(message)

    def _sampling_changed(self, active: bool) -> None:
        if not active:
            self._clear_point_samples()

    def _clear_point_samples(self) -> None:
        self._point_samples.clear()
        self.preview_canvas.set_sample_text("")

    def _sample_pixel(self, x: int, y: int) -> None:
        if not self.chart_controls.sample_button.isChecked():
            return
        frame = self.preview_service._cached_frame
        result = self._latest_preview
        if (
            frame is None
            or result is None
            or self.preview_service._cached_path != self.state.raw_path
        ):
            self.chart_controls.status.setText(
                tr_ui(
                    _CTX,
                    "sample.need_preview",
                    "Load an up-to-date preview to sample",
                )
            )
            return
        if not result.calibrated_rgb:
            self.chart_controls.status.setText(
                tr_ui(
                    _CTX,
                    "sample.no_profile",
                    "No calibrated profile: Lab unavailable",
                )
            )
            return
        if len(self._point_samples) >= 20:
            self.chart_controls.status.setText(
                tr_ui(
                    _CTX,
                    "sample.limit_reached",
                    "Limit of 20 samples reached; clear samples to continue",
                )
            )
            return
        region = Region(x, y, x + 1, y + 1)
        patch = PatchRegion(
            "point", region, region.raw_support(), raw_selection=np.ones((2, 2), dtype=bool)
        )
        invalid = frame.buffer.masks.invalid if frame.buffer.masks is not None else None
        try:
            color = preview_patch_color(
                result.linear_rgb,
                patch,
                calibrated_rgb=True,
                color_space="srgb",
                invalid_mask=invalid,
            )
        except ValueError as exc:
            self.chart_controls.status.setText(
                tr_ui(_CTX, "sample.measure_failed", "Cannot measure sample: {exc}").format(exc=exc)
            )
            return
        lab = color["lab"]
        if lab is None:
            self.chart_controls.status.setText(
                tr_ui(_CTX, "sample.no_cfa_cells", "Sample has no valid CFA cells")
            )
            return
        self._point_samples.append(
            f"{len(self._point_samples) + 1:02d}  {lab[0]:.2f}  {lab[1]:.2f}  {lab[2]:.2f}"
        )
        self.preview_canvas.set_sample_text(
            tr_ui(
                _CTX, "sample.overlay_header", "Lab D50 · preview\nNo.      L*       a*       b*\n"
            )
            + "\n".join(self._point_samples)
        )

    def _preview_lens_kwargs(self) -> dict:
        """Chart positions are read from the RAW, so the preview keeps its geometry while one is placed."""
        options = lens_options_from_parameters(self.state.params)
        self.optics_section.lens_manual.set_geometry_hidden(
            bool(self._chart_patches or self._chart_geometry_hold)
        )
        if options is None:
            return {}
        if (
            not options["lens_id"]
            and "tca" not in options
            and not lens_source_status(self.state.manifest_path, self.state.inspection)["cal"][
                "available"
            ]
        ):
            return {}
        if self._chart_patches or self._chart_geometry_hold:
            components = [c for c in options["components"] if c == "vignetting"]
            if not components:
                return {}
            options = {**options, "components": components}
        return {"lens_options": options}

    def _hold_geometry_for_chart(self) -> bool:
        """True when the preview must be redrawn without geometric correction first."""
        options = self._preview_lens_kwargs().get("lens_options")
        if options is None or set(options["components"]) <= {"vignetting"}:
            return False
        self._chart_geometry_hold = True
        self.state.preview_requested.emit()
        self.chart_controls.status.setText(
            tr_ui(
                _CTX,
                "chart.lens_geometry_hold",
                "Lens geometry is now hidden in the preview; place or detect the chart again",
            )
        )
        return True

    def _schedule_preview(self) -> None:
        self._clear_point_samples()
        self._calibration_inputs = None
        self._preview_generation += 1
        self._latest_preview = None
        if self._has_chart_measurements and self._chart_patches and self.state.raw_path is not None:
            self.measurements_table.clear_measurements(
                tr_ui(
                    _CTX, "preview.remeasure_pending", "Updating preview; re-measurement pending..."
                )
            )
        else:
            msg = tr_ui(_CTX, "preview.settings_changed", "Settings changed; please re-measure.")
            self.measurements_table.clear_measurements(msg)
            self.delta_tab.clear_plot(msg)
            self.oecf_tab.clear_plot(msg, drop_diagnosis=True)
            self.wb_tab.clear_plot(msg, drop_diagnosis=True)
        if self.state.raw_path is not None and not self.input_section.suppress_auto_preview:
            self.statusBar().showMessage(tr_ui(_CTX, "preview.updating", "Updating preview…"))
            self._preview_timer.start()

    def _run_fast_preview(self, *, origin: str = "gui") -> str | None:
        if self.state.calibration_validation_pending:
            return
        raw_path = self.state.raw_path
        if raw_path is None:
            return
        task_id = self.state.tasks.begin(
            tr_ui(_CTX, "preview.task_name", "Generating preview"), origin=origin, kind=PREVIEW
        )
        if task_id is None:
            self._preview_deferred = True
            return
        self._show_task(task_id, tr_ui(_CTX, "preview.task_progress", "Generating preview…"))
        self._preview_generation += 1
        gen = self._preview_generation
        p = self.state.params
        self._log(
            tr_ui(
                _CTX,
                "preview.log.requested",
                "Fast preview requested: RAW={raw_name}, WB={wb_mode}, exposure={ev} EV; "
                "algorithm=superpixel",
            ).format(raw_name=raw_path.name, wb_mode=p.wb_mode, ev=p.exposure_ev)
        )

        worker = FunctionWorker(
            render_stored_preview,
            self.preview_service,
            self.state.scratch,
            raw_path,
            manifest_path=self.state.manifest_path,
            profile_path=self.state.profile_path,
            color_source=self.state.engine_color_source(),
            **(
                {"recipe_authorization": self.state.recipe_authorization}
                if self.state.recipe_authorization
                else {}
            ),
            wb_mode=p.wb_mode,
            exposure_ev=p.exposure_ev,
            camera_neutral_override=self.state.chart_neutral,
            chart_tone_nodes=self.state.chart_tone_nodes,
            chart_exposure_gain=self.state.chart_exposure_gain,
            # Automatic is analyzed once estimated or applied, never just by choosing it.
            lca_enabled=p.lca_enabled
            and (
                p.lca_method == "manual"
                or p.aberration_apply
                or self.state.lca_estimate_for == self.state.raw_path
            ),
            lca_options=manual_lca_request(p),
            lca_apply=p.aberration_apply,
            apply_hue_sat_map=p.apply_hue_sat_map,
            apply_look_table=p.apply_look_table,
            apply_tone_curve=p.apply_tone_curve,
            apply_baseline_exposure=p.apply_baseline_exposure,
            **self._preview_lens_kwargs(),
            **({"lens_draft": True} if self.state.lens_draft else {}),
            backend=compute_device(),
            signals_parent=self,
        )
        self._track_task_worker(worker, task_id)
        worker.signals.finished.connect(lambda res: self._on_preview_ready(gen, res))
        baseline_requested = p.apply_baseline_exposure
        worker.signals.error.connect(
            lambda message: self._on_preview_error(gen, baseline_requested, message)
        )
        self._submit_task_worker(worker, task_id)
        return task_id

    def _on_preview_error(self, generation: int, baseline_requested: bool, message: str) -> None:
        if generation != self._preview_generation:
            return
        if message.startswith(CANCELLED_PREFIX):
            self.state.error_occurred.emit(message)
            return
        first_line = message.splitlines()[0] if message else ""
        missing_baseline = first_line.startswith(
            (
                "[MISSING_CALIBRATION_CONTEXT] CATALOG_BASELINE_EXPOSURE_UNAVAILABLE:",
                "[MISSING_CALIBRATION_CONTEXT] CATALOG_BASELINE_EXPOSURE_NOT_DOWNLOADED:",
            )
        )
        if baseline_requested and self.state.params.apply_baseline_exposure and missing_baseline:
            self.state.warning_occurred.emit(
                tr_ui(
                    _CTX,
                    "preview.baseline_unavailable_disabled",
                    "BaselineExposure is unavailable or ambiguous for this camera. "
                    "It has been turned off; the preview will be regenerated without it.",
                )
            )
            if self.color_section.baseline_check.isChecked():
                self.color_section.baseline_check.setChecked(False)
            else:
                self.state.params.apply_baseline_exposure = False
                self.state.notify_params_changed(refresh_preview=True)
            return
        self.optics_section.lca.show_failure(message.splitlines()[0] if message else "")
        self.state.error_occurred.emit(message)

    def _lca_analysis_made(
        self, path: Path, request: dict[str, Any], diagnostics: dict[str, Any]
    ) -> None:
        """Keep an analysis asked from the Optics panel and show it without a new preview."""
        self.preview_service.remember_lca_analysis(path, request, diagnostics)
        p = self.state.params
        if path != self.state.raw_path or request != manual_lca_request(p):
            return
        shown = {**diagnostics, "in_image": bool(p.aberration_apply and diagnostics.get("applied"))}
        self.lca_tab.show_diagnostics(shown)
        self.optics_section.lca.show_analysis(shown)
        if self._latest_preview is not None:
            self._latest_preview.lca_diagnostics = shown

    def _show_preview_statistics(self) -> tuple[int, int, float, float]:
        """Histogram, clipping fractions and size of the kept part of the fast preview."""
        result = self._latest_preview
        if result is None:
            return 0, 0, 0.0, 0.0
        crop = crop_from_parameters(self.state.params)
        linear, xyz, below, above = kept_statistics(result, crop)
        self.histogram.update_from_rgb(
            linear, below_zero_fraction=below, above_one_fraction=above, xyz_d50=xyz
        )
        h, w = result.display_rgb_u8.shape[:2]
        framing = self.preview_canvas.framing.cropped(crop)  # as exported
        w, h = (round(v) for v in framing.output_size(w, h))
        self.zoom_bar.set_status_text(
            tr_ui(
                _CTX,
                "preview.zoom.status",
                "Fast preview (superpixel): {w}×{h} px · {lca}",
            ).format(w=w, h=h, lca=self._preview_lca_label)
        )
        return w, h, below, above

    def _on_preview_ready(self, generation: int, result: PreviewResult) -> None:
        if generation != self._preview_generation:
            return
        self._latest_preview = result
        if result.backend != self._logged_preview_backend:
            self._logged_preview_backend = result.backend
            self._log(
                tr_ui(_CTX, "preview.log.backend", "Preview computed on: {backend}").format(
                    backend=result.backend.upper()
                )
            )
        self.lca_tab.show_diagnostics(result.lca_diagnostics)
        self.optics_section.lca.show_analysis(result.lca_diagnostics)
        self.optics_section.show_lens_diagnostics(result.lens_diagnostics)
        reset_zoom = not self._has_preview_image
        self._has_preview_image = True
        self.preview_canvas.set_image(result.display_rgb_u8, reset_zoom=reset_zoom)
        if self.loupe_dialog is not None:
            self.loupe_dialog.set_preview(result.display_rgb_u8)
        lca = result.lca_diagnostics
        if lca is None:
            lca_label = tr_ui(_CTX, "preview.lca.disabled", "LCA disabled")
        elif lca.get("in_image", lca.get("applied")):
            lca_label = tr_ui(_CTX, "preview.lca.applied", "LCA applied")
            if lca.get("status") == "CORRECTION_APPLIED_LOCAL_EVIDENCE":
                lca_label += " " + tr_ui(_CTX, "preview.lca.local_evidence", "(local evidence)")
        elif lca.get("applied") or lca.get("status") == "NOT_ANALYZED":
            lca_label = tr_ui(_CTX, "preview.lca.analysis_only", "LCA not in the preview")
        else:
            lca_label = tr_ui(_CTX, "preview.lca.not_applied", "LCA not applied ({status})").format(
                status=lca.get(
                    "status", tr_ui(_CTX, "preview.lca.no_diagnostics", "no diagnostics")
                )
            )
        self._preview_lca_label = lca_label
        w, h, below, above = self._show_preview_statistics()
        self._log(
            tr_ui(
                _CTX,
                "preview.log.completed",
                "Preview completed: {w}×{h} px; fraction < 0: {below}, fraction > 1: {above}; {lca}",
            ).format(w=w, h=h, below=f"{below:.6g}", above=f"{above:.6g}", lca=lca_label)
        )
        self.zoom_bar.set_low_quality_warning(True)
        self.statusBar().showMessage(
            tr_ui(_CTX, "preview.status.updated", "Preview updated: {lca}.").format(lca=lca_label)
        )
        if self._has_chart_measurements and self._chart_patches:
            self._start_chart_measurement(switch_tab=False)
