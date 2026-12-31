"""Main window: chart placement, detection and measurement."""

from __future__ import annotations

import hashlib

import numpy as np
from PySide6.QtWidgets import (
    QMessageBox,
)

from scientific_raw.execution.cancellation import check_cancelled
from scientific_raw.execution.tasks import (
    CHART_MEASURE,
)
from scientific_raw.gui.preview_service import PreviewResult
from scientific_raw.gui.window_parts.attributes import WindowAttributes
from scientific_raw.gui.workers import FunctionWorker
from scientific_raw.i18n import (
    tr_ui,
)
from scientific_raw.measurement.catalog import neutral_patch_ids
from scientific_raw.measurement.chart_detection import detect_colour_checker_classic
from scientific_raw.measurement.chart_geometry import (
    fit_detected_orientation,
    footprint_needs_transpose,
    oriented_aspect_ratio,
    rotated_chart_regions,
)
from scientific_raw.measurement.color_readings import preview_patch_color
from scientific_raw.measurement.plot_data import (
    graph_data,
)
from scientific_raw.measurement.reference_color import (
    cgats_reference,
    delta_e_for_xyz,
    manifest_reference,
    xyz_to_lab,
)
from scientific_raw.measurement.regions import measure_cfa
from scientific_raw.provenance.develop_recipe import has_cal
from scientific_raw.workflows.inputs import _resolve_profile_inputs

_CTX = "MainWindow"


class ChartActions(WindowAttributes):
    """Main window: chart placement, detection and measurement."""

    def _clear_chart(self, *_args: object) -> None:
        self._has_chart_measurements = False
        self._wb_baseline_measurements = None
        self._tone_baseline_points = None
        if self.state.recipe_authorization is None:
            self._drop_chart_wb()
        self._calibration_inputs = None
        self._chart_patches = ()
        self.state.noise_chart_regions = ()
        self.state.noise_chart_capture_sha256 = None
        self.state.invalidate_noise_diagnostics()
        self.measurements_table.clear_measurements()
        self.delta_tab.clear_plot()
        self.oecf_tab.clear_plot()
        self.wb_tab.clear_plot()
        self.preview_canvas.clear_chart_roi()
        if self._chart_geometry_hold:
            self._chart_geometry_hold = False
            self.state.preview_requested.emit()
        self.histogram.clear_measured_patches()

    def _invalidate_chart_measurement(self) -> None:
        self._has_chart_measurements = False
        self._wb_baseline_measurements = None
        self._tone_baseline_points = None
        if self.state.recipe_authorization is None:
            self._drop_chart_wb()
        self._calibration_inputs = None
        self._chart_patches = ()
        self.state.noise_chart_regions = ()
        self.state.noise_chart_capture_sha256 = None
        self.state.invalidate_noise_diagnostics()
        remeasure = tr_ui(_CTX, "chart.msg_roi_changed", "The ROI has changed; measure again.")
        self.measurements_table.clear_measurements(remeasure)
        self.delta_tab.clear_plot(remeasure)
        self.oecf_tab.clear_plot(remeasure)
        self.wb_tab.clear_plot(remeasure)
        self.histogram.clear_measured_patches()

    def _place_chart(self) -> None:
        if self._hold_geometry_for_chart():
            return
        if self.chart_controls.chart_combo.currentData() is None:
            self.chart_controls.status.setText(
                tr_ui(_CTX, "chart.select_from_catalog", "Select a chart from the catalog")
            )
            return
        try:
            catalog = self.chart_controls.catalog
            chart = next(
                c for c in catalog.charts if c.id == self.chart_controls.chart_combo.currentData()
            )
            self.preview_canvas.place_chart_roi(
                oriented_aspect_ratio(chart.aspect_ratio, self.chart_controls.orientation()),
                chart.rotation_allowed,
            )
        except ValueError as exc:
            self.chart_controls.status.setText(str(exc))

    def _chart_orientation_changed(self, orientation: int) -> None:
        """Re-assign patches inside the ROI; turn the footprint only if it no longer fits."""
        previous, self._chart_orientation = self._chart_orientation, orientation
        roi = self.preview_canvas.chart_roi
        catalog = self.chart_controls.catalog
        if roi is None or catalog is None:
            return
        ident = self.chart_controls.chart_combo.currentData()
        chart = next((c for c in catalog.charts if c.id == ident), None)
        if chart is None:
            return
        self._invalidate_chart_measurement()
        size = roi.size()
        if (previous - orientation) % 180 and footprint_needs_transpose(
            float(size.x()), float(size.y()), chart.aspect_ratio, orientation
        ):
            self.preview_canvas.transpose_chart_roi()
        else:
            self.preview_canvas.refresh_chart_roi()

    def _auto_detect_chart(self, *, origin: str = "gui", angle: float | None = None) -> str | None:
        if self._hold_geometry_for_chart():
            return None
        preview = self._latest_preview
        if preview is None or self.preview_canvas._image_shape is None:
            self.chart_controls.status.setText(
                tr_ui(
                    _CTX, "chart.detect.need_preview", "Load a preview before detecting the chart"
                )
            )
            return
        chart_id = self.chart_controls.chart_combo.currentData()
        if chart_id != "classic":
            self.chart_controls.status.setText(
                tr_ui(
                    _CTX,
                    "chart.detect.requires_classic",
                    "Automatic detection requires ColorChecker Classic.",
                )
            )
            return
        catalog = self.chart_controls.catalog
        chart = next((c for c in catalog.charts if c.id == chart_id), None) if catalog else None
        if chart is None:
            self.chart_controls.status.setText(
                tr_ui(_CTX, "chart.select_from_catalog", "Select a chart from the catalog")
            )
            return

        task_id = self.state.tasks.begin(
            tr_ui(_CTX, "chart.detect.task_name", "Detecting chart"), origin=origin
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
        self._show_task(task_id, tr_ui(_CTX, "chart.detect.task_progress", "Detecting chart…"))

        self.chart_controls.auto_button.setEnabled(False)
        self.chart_controls.status.setText(
            tr_ui(_CTX, "chart.detect.searching", "Searching for ColorChecker chart…")
        )
        worker = FunctionWorker(
            detect_colour_checker_classic,
            preview.display_rgb_u8,
            chart_id=chart_id,
            signals_parent=self,
        )

        def finish_detection(candidates: object) -> None:
            valid = (
                isinstance(candidates, list)
                and len(candidates) == 1
                and self._latest_preview is preview
                and self.chart_controls.chart_combo.currentData() == chart_id
            )
            self._finish_task(
                task_id,
                None
                if valid
                else tr_ui(_CTX, "chart.detect.no_valid_chart", "Detection without a valid chart"),
            )
            self._on_auto_detect_finished(preview, chart_id, chart.rotation_allowed, candidates)
            if (
                angle is not None
                and isinstance(candidates, list)
                and len(candidates) == 1
                and self._latest_preview is preview
                and self.preview_canvas.chart_roi is not None
            ):
                self.preview_canvas.chart_roi.setAngle(
                    self.preview_canvas.framing.sensor_angle(float(angle)), finish=True
                )

        worker.signals.finished.connect(finish_detection)
        worker.signals.error.connect(
            lambda message: self._finish_task(
                task_id,
                message.splitlines()[0],
                status="cancelled" if worker.cancelled else None,
            )
        )
        worker.signals.error.connect(self._on_auto_detect_error)
        self._submit_task_worker(worker, task_id)
        return task_id

    def _on_auto_detect_finished(
        self,
        preview: PreviewResult,
        chart_id: object,
        rotation_allowed: bool,
        candidates: object,
    ) -> None:
        self.chart_controls.auto_button.setEnabled(
            self.preview_tabs.currentWidget() is not self.hfp_tab
        )
        if (
            self._latest_preview is not preview
            or self.chart_controls.chart_combo.currentData() != chart_id
            or self.preview_tabs.currentWidget() is self.hfp_tab
        ):
            self.chart_controls.status.setText(
                tr_ui(
                    _CTX,
                    "chart.detect.discarded",
                    "Image or chart changed during detection; result discarded.",
                )
            )
            return
        detected = list(candidates) if isinstance(candidates, list) else []
        if not detected:
            message = tr_ui(
                _CTX,
                "chart.detect.not_found_msg",
                "Could not find the ColorChecker chart in the image.",
            )
            self.chart_controls.status.setText(message)
            QMessageBox.information(
                self,
                tr_ui(_CTX, "chart.detect.not_found_title", "Chart not found"),
                message,
            )
            return
        if len(detected) != 1:
            self.chart_controls.status.setText(
                tr_ui(
                    _CTX,
                    "chart.detect.multiple",
                    "Detected {count} charts. Adjust the ROI manually.",
                ).format(count=len(detected))
            )
            return
        try:
            height, width = preview.display_rgb_u8.shape[:2]
            # The detector orders corners on the sensor image; the ROI must be upright as seen.
            quad = self.preview_canvas.framing.order_quad(detected[0].corners, width, height)
            catalog = self.chart_controls.catalog
            chart = next((c for c in catalog.charts if c.id == chart_id), None) if catalog else None
            if chart is not None:
                self.chart_controls.set_orientation(
                    fit_detected_orientation(
                        preview.display_rgb_u8,
                        quad,
                        chart.sample_pattern,
                        neutral_patch_ids(chart, ()),
                        chart.aspect_ratio,
                        self.chart_controls.orientation(),
                    )
                )
            self.preview_canvas.place_chart_roi_from_corners(
                quad, rotation_allowed=rotation_allowed
            )
        except ValueError as exc:
            self.chart_controls.status.setText(str(exc))
            return
        self._log(
            tr_ui(
                _CTX,
                "chart.detect.success_log",
                "ColorChecker Classic chart detected automatically; verify the ROI before measuring.",
            )
        )

    def _on_auto_detect_error(self, error: str) -> None:
        self.chart_controls.auto_button.setEnabled(
            self.preview_tabs.currentWidget() is not self.hfp_tab
        )
        first_line = (
            error.strip().splitlines()[0]
            if error.strip()
            else tr_ui(_CTX, "chart.detect.error_generic", "Detection error")
        )
        self.chart_controls.status.setText(
            tr_ui(_CTX, "chart.detect.error_status", "Detection error: {detail}").format(
                detail=first_line
            )
        )
        self._warning(
            tr_ui(
                _CTX,
                "chart.detect.error_warning",
                "Automatic chart detection error: {detail}",
            ).format(detail=first_line)
        )

    def _update_chart_regions(self, bounds: object) -> None:
        self._chart_patches = ()
        self.state.noise_chart_regions = ()
        self.state.noise_chart_capture_sha256 = None
        self.state.invalidate_noise_diagnostics()
        self.preview_canvas.set_patch_regions(())
        if (
            bounds is None
            or self.chart_controls.catalog is None
            or self.preview_canvas._image_shape is None
        ):
            return
        ident = self.chart_controls.chart_combo.currentData()
        chart = next((c for c in self.chart_controls.catalog.charts if c.id == ident), None)
        if chart is None:
            return
        try:
            self._chart_patches = rotated_chart_regions(
                chart.sample_pattern,
                bounds,
                self.preview_canvas._image_shape,
                orientation=self.chart_controls.orientation(),
            )
        except (ValueError, KeyError, TypeError) as exc:
            self.chart_controls.status.setText(str(exc))
            return
        self.preview_canvas.set_patch_regions(self._chart_patches, chart.neutral_sequence)
        if (
            self.state.inspection is not None
            and self.preview_service._cached_path == self.state.raw_path
            and self.preview_service._cached_frame is not None
            and self.preview_service._cached_frame.source_sha256
            == self.state.inspection.file_sha256
        ):
            self.state.noise_chart_regions = self._chart_patches
            self.state.noise_chart_capture_sha256 = self.state.inspection.file_sha256
        self.chart_controls.status.setText(
            tr_ui(
                _CTX,
                "chart.regions.summary",
                "{count} patches; cyan: catalog neutral; yellow: readout (60 % per side). Unverified.",
            ).format(count=len(self._chart_patches))
        )

    def _start_chart_measurement(
        self, *, switch_tab: bool = True, origin: str = "gui"
    ) -> str | None:
        """Measure chart pixels off the Qt thread and apply only current results."""
        frame = self.preview_service._cached_frame
        pattern = self.preview_service._cached_pattern
        result = self._latest_preview
        if (
            not self._chart_patches
            or frame is None
            or pattern is None
            or result is None
            or self.preview_service._cached_path != self.state.raw_path
        ):
            self.chart_controls.status.setText(
                tr_ui(
                    _CTX,
                    "chart.measure.need_preview",
                    "Load an up-to-date preview and place a compatible chart",
                )
            )
            return
        task_id = self.state.tasks.begin(
            tr_ui(_CTX, "chart.measure.task_name", "Measuring chart"),
            origin=origin,
            kind=CHART_MEASURE,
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
            task_id,
            tr_ui(_CTX, "chart.measure.task_progress", "Measuring chart and computing results…"),
        )
        patches = tuple(self._chart_patches)
        raw_path = self.state.raw_path
        revision = self._preview_generation
        color_space = self.measurements_table.color_space.currentData()
        invalid = frame.buffer.masks.invalid if frame.buffer.masks is not None else None

        def measure() -> list:
            def patch(p):  # type: ignore[no-untyped-def]
                check_cancelled()
                return (
                    p.patch_id,
                    measure_cfa(frame.buffer.data, pattern, p.raw, invalid, p.raw_selection),
                    preview_patch_color(
                        result.linear_rgb,
                        p,
                        calibrated_rgb=result.calibrated_rgb,
                        color_space=color_space,
                        invalid_mask=invalid,
                    ),
                )

            return [patch(p) for p in patches]

        worker = FunctionWorker(measure, signals_parent=self)

        def ready(measurements: list) -> None:
            if (
                self._closed
                or self._latest_preview is not result
                or self.state.raw_path != raw_path
                or self._preview_generation != revision
                or tuple(map(id, self._chart_patches)) != tuple(map(id, patches))
            ):
                self._finish_task(
                    task_id,
                    tr_ui(_CTX, "task.discarded", "Result discarded: session changed"),
                )
                return
            try:
                self._measure_chart_cfa(
                    switch_tab=switch_tab, _precomputed=measurements, _defer_noise=True
                )
            except Exception as exc:
                self._finish_task(task_id, str(exc))
                self.state.error_occurred.emit(str(exc))
                return
            self._finish_task(task_id, None)
            self._evaluate_noise_chart(baseline_only=True)

        def failed(message: str) -> None:
            self._finish_task(task_id, message.splitlines()[0])
            self.chart_controls.status.setText(
                tr_ui(_CTX, "chart.measure.failed", "Cannot measure: {detail}").format(
                    detail=message.splitlines()[0]
                )
            )

        worker.signals.finished.connect(ready)
        worker.signals.error.connect(failed)
        self._submit_task_worker(worker, task_id)
        return task_id

    def _measure_chart_cfa(
        self,
        *,
        switch_tab: bool = True,
        _precomputed: list | None = None,
        _defer_noise: bool = False,
    ) -> None:
        frame = self.preview_service._cached_frame
        pattern = self.preview_service._cached_pattern
        result = self._latest_preview
        if (
            not self._chart_patches
            or frame is None
            or pattern is None
            or result is None
            or self.preview_service._cached_path != self.state.raw_path
        ):
            self.chart_controls.status.setText(
                tr_ui(
                    _CTX,
                    "chart.measure.need_preview",
                    "Load an up-to-date preview and place a compatible chart",
                )
            )
            return
        invalid = frame.buffer.masks.invalid if frame.buffer.masks is not None else None
        try:
            measurements = (
                _precomputed
                if _precomputed is not None
                else [
                    (
                        p.patch_id,
                        measure_cfa(frame.buffer.data, pattern, p.raw, invalid, p.raw_selection),
                        preview_patch_color(
                            result.linear_rgb,
                            p,
                            calibrated_rgb=result.calibrated_rgb,
                            color_space=self.measurements_table.color_space.currentData(),
                            invalid_mask=invalid,
                        ),
                    )
                    for p in self._chart_patches
                ]
            )
        except ValueError as exc:
            self.chart_controls.status.setText(
                tr_ui(_CTX, "chart.measure.failed", "Cannot measure: {detail}").format(detail=exc)
            )
            return
        comparison_status = tr_ui(
            _CTX, "chart.measure.no_profile_lab", "No profile: Lab unavailable"
        )
        reference = None
        if result.calibrated_rgb:
            try:
                chart_id = self.chart_controls.chart_combo.currentData()
                if self.chart_controls.cgats_table is not None:
                    reference = cgats_reference(self.chart_controls.cgats_table, chart_id)
                elif has_cal(self.state.manifest_path):
                    reference = manifest_reference(self.state.manifest_path, chart_id)
                else:
                    raise ValueError(
                        tr_ui(
                            _CTX,
                            "chart.measure.need_cal_or_cgats",
                            "Select a calibration JSON or CGATS",
                        )
                    )
                for ident, _, color in measurements:
                    if color.get("xyz_d50") is not None:
                        color["lab"] = xyz_to_lab(color["xyz_d50"], reference.white_xyz)
                        if ident in reference.labs:
                            color["delta_e"] = delta_e_for_xyz(
                                color["xyz_d50"], reference.labs[ident], reference.white_xyz
                            )
                comparison_status = reference.description
            except (OSError, ValueError, TypeError, AttributeError) as exc:
                reference = None
                for _, _, color in measurements:
                    color.pop("delta_e", None)
                comparison_status = str(exc)
        self.measurements_table.show_measurements(
            measurements, result.calibrated_rgb, comparison_status
        )
        catalog = self.chart_controls.catalog
        chart = (
            next(
                (
                    c
                    for c in catalog.charts
                    if c.id == self.chart_controls.chart_combo.currentData()
                ),
                None,
            )
            if catalog
            else None
        )
        neutral_ids = (
            neutral_patch_ids(chart, tuple(p.patch_id for p in self._chart_patches))
            if chart
            else ()
        )
        self._noise_neutral_ids = neutral_ids
        if not _defer_noise:
            self._evaluate_noise_chart(baseline_only=True)
        tone_applied = (
            self.state.chart_tone_nodes is not None or self.state.chart_exposure_gain is not None
        )
        if self.state.chart_neutral is None and not tone_applied:
            self._wb_baseline_measurements = measurements
        if not tone_applied:
            _, self._tone_baseline_points = graph_data(measurements, reference, neutral_ids)
        override_active = self.state.chart_neutral is not None or tone_applied
        self.delta_tab.show_delta(
            measurements,
            reference,
            comparison_status,
            baseline_measurements=self._wb_baseline_measurements,
            override_active=override_active,
        )
        self.oecf_tab.show_measurement(
            measurements,
            reference,
            neutral_ids,
            comparison_status,
            baseline_points=self._tone_baseline_points,
            applied=tone_applied,
        )
        self.wb_tab.show_measurement(
            measurements,
            reference,
            neutral_ids,
            comparison_status,
            baseline_measurements=self._wb_baseline_measurements,
            applied=self.state.chart_neutral is not None,
        )
        self._calibration_inputs = (measurements, reference, neutral_ids)
        self._has_chart_measurements = True
        patch_samples_list = []
        for p in self._chart_patches:
            reg = p.preview
            vals = result.linear_rgb[reg.y0 : reg.y1, reg.x0 : reg.x1]
            if p.raw_selection is not None and p.raw_selection.shape == (
                vals.shape[0] * 2,
                vals.shape[1] * 2,
            ):
                cells = p.raw_selection.reshape(vals.shape[0], 2, vals.shape[1], 2).all(axis=(1, 3))
                sel = vals[cells]
            else:
                sel = vals.reshape(-1, 3)
            if sel.size:
                patch_samples_list.append(sel)
        patch_samples = np.concatenate(patch_samples_list, axis=0) if patch_samples_list else None
        patch_means = [
            (ident, color["rgb"])
            for ident, _, color in measurements
            if color.get("rgb") is not None
        ]
        self.histogram.set_measured_patches(patch_samples, patch_means)
        self._sync_chart_apply_controls()
        if switch_tab:
            self.preview_tabs.setCurrentWidget(self.measurements_table)
        self._log(
            tr_ui(
                _CTX,
                "chart.measure.log",
                "{count} patches measured; DN and provisional preview color, saturation not excluded.",
            ).format(count=len(measurements))
        )
        detail = (
            tr_ui(_CTX, "chart.measure.detail_rgb_lab", "provisional preview RGB and Lab")
            if result.calibrated_rgb
            else tr_ui(
                _CTX,
                "chart.measure.detail_rgb_only",
                "provisional camera RGB; Lab unavailable",
            )
        )
        self.chart_controls.status.setText(
            tr_ui(_CTX, "chart.measure.status", "{count} patches measured; {detail}.").format(
                count=len(measurements), detail=detail
            )
        )

    def _refresh_measurement_color(self) -> None:
        if self.measurements_table.table.rowCount():
            self._start_chart_measurement(switch_tab=False)

    def _reference_changed(self) -> None:
        self._drop_chart_wb()
        self._refresh_measurement_color()

    def _chart_evidence(self, patch_ids: list[str]) -> dict:
        frame = self.preview_service._cached_frame
        if frame is None or frame.source_sha256 is None:
            raise ValueError("the capture hash is missing")
        _, manifest_hash, profile, _ = _resolve_profile_inputs(
            self.state.manifest_path,
            self.state.profile_path,
            sensor=frame.sensor,
            mode="standard",
            color_source=self.state.engine_color_source(),
        )
        if profile is None or profile.profile_sha256 is None:
            raise ValueError("the profile hash is missing")
        wanted = set(patch_ids)
        return {
            "capture_sha256": frame.source_sha256,
            "manifest_sha256": manifest_hash,
            "profile_sha256": profile.profile_sha256,
            "reference_sha256": self.chart_controls.cgats_table.sha256
            if self.chart_controls.cgats_table
            else manifest_hash,
            "catalog_sha256": self.chart_controls.catalog.sha256
            if self.chart_controls.catalog
            else None,
            "chart_id": self.chart_controls.chart_combo.currentData(),
            "chart_orientation": self.chart_controls.orientation(),
            "reference_mapping": "numeric_order_or_classic_coordinate",
            "reference_illuminant": "D50",
            "reference_observer": "CIE_1931_2",
            "reference_white_xyz": self._calibration_inputs[1].white_xyz.tolist()
            if self._calibration_inputs and self._calibration_inputs[1]
            else None,
            "raw_assumption": "linearization_unverified_scalar_black",
            "sampling_fraction": 0.6,
            "coordinate_system": "RAW_VISIBLE",
            "preview_to_raw_scale": 2,
            "visible_shape": list(frame.buffer.data.shape),
            "cfa_pattern_visible": [list(row) for row in self.preview_service._cached_pattern],
            "patches": [
                {
                    "id": p.patch_id,
                    "sampling_polygon_preview": [list(v) for v in p.sampling_polygon],
                    "raw_bounds": [p.raw.x0, p.raw.y0, p.raw.x1, p.raw.y1],
                    "selection_mask_sha256": hashlib.sha256(p.raw_selection.tobytes()).hexdigest(),
                }
                for p in self._chart_patches
                if p.patch_id in wanted
            ],
        }
