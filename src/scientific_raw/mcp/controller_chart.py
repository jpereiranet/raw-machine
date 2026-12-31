"""Agent controller: control chart, its diagnostics and noise test."""

from __future__ import annotations

import base64
import hashlib
import threading
from copy import deepcopy
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

import numpy as np

from scientific_raw.core.errors import ErrorCode
from scientific_raw.core.framing import capture_framing
from scientific_raw.execution.tasks import (
    CHART_MEASURE,
    CHART_TONE,
    CHART_WB,
)
from scientific_raw.mcp.exceptions import (
    McpParameterError,
    McpPreconditionError,
    ScientificRawMcpError,
)
from scientific_raw.measurement.catalog import neutral_patch_ids
from scientific_raw.measurement.cgats import read_cgats
from scientific_raw.measurement.chart_detection import detect_colour_checker_classic
from scientific_raw.measurement.chart_geometry import (
    CHART_ORIENTATIONS,
    fit_detected_orientation,
    footprint_needs_transpose,
    oriented_aspect_ratio,
    rotated_chart_regions,
    transpose_corners,
)
from scientific_raw.measurement.color_readings import preview_patch_color
from scientific_raw.measurement.reference_color import (
    LabReference,
    cgats_reference,
    delta_e_for_xyz,
    manifest_reference,
    xyz_to_lab,
)
from scientific_raw.measurement.regions import measure_cfa
from scientific_raw.measurement.tonal import ExposureDiagnostic

if TYPE_CHECKING:
    pass
from scientific_raw.mcp.controller_attributes import ControllerAttributes


class ChartTools(ControllerAttributes):
    """Agent controller: control chart, its diagnostics and noise test."""

    def get_chart_analysis(self) -> dict[str, Any]:
        """Return structured current and baseline chart series used by OECF and WB."""
        active = self.session.tasks.snapshot()["active"]
        if active is not None and active["kind"] in {CHART_MEASURE, CHART_WB, CHART_TONE}:
            raise ScientificRawMcpError(
                "The chart analysis is in progress.",
                code="TASK_BUSY",
                stage="chart",
                details={"active": active},
            )
        from scientific_raw.measurement.plot_data import graph_data, wb_calibration_plot_data

        def safe(value: Any) -> Any:
            if isinstance(value, np.ndarray):
                return safe(value.tolist())
            if isinstance(value, np.generic):
                return safe(value.item())
            if isinstance(value, float) and not np.isfinite(value):
                return None
            if isinstance(value, dict):
                return {str(k): safe(v) for k, v in value.items()}
            if isinstance(value, (tuple, list)):
                return [safe(v) for v in value]
            return value

        win = self._window()
        inputs = (
            win._calibration_inputs
            if win is not None
            else (
                (self._headless_measurements, self._headless_reference, self._headless_neutral_ids)
                if self._headless_measurements is not None
                else None
            )
        )
        if inputs is None:
            raise McpPreconditionError(
                "There are no chart measurements.",
                stage="chart",
                missing_prerequisite="chart_measurements",
            )
        measurements, reference, neutral_ids = inputs
        bars, points = graph_data(measurements, reference, neutral_ids)
        for bar in bars:
            bar["color"] = [int(value) for value in bar["color"]]
        wb = (
            wb_calibration_plot_data(measurements, reference, neutral_ids)
            if reference is not None
            else None
        )
        if wb is not None:
            wb = {k: v.tolist() if isinstance(v, np.ndarray) else v for k, v in wb.items()}
        baseline = getattr(win, "_wb_baseline_measurements", None) if win is not None else None
        baseline_wb = (
            wb_calibration_plot_data(baseline, reference, neutral_ids)
            if baseline is not None and reference is not None
            else None
        )
        if baseline_wb is not None:
            baseline_wb = {
                k: v.tolist() if isinstance(v, np.ndarray) else v for k, v in baseline_wb.items()
            }
        return self._envelope(
            action="get_chart_analysis",
            stage="chart",
            summary="Chart series.",
            data={
                "capture_sha256": self.session.inspection.file_sha256
                if self.session.inspection
                else None,
                "manifest_sha256": self.session.calibration.manifest_sha256
                if self.session.calibration
                else None,
                "chart_id": win.chart_controls.chart_combo.currentData()
                if win is not None
                else self._headless_chart_id,
                "chart_orientation": self._chart_orientation(),
                "reference": reference.description if reference is not None else None,
                "reference_white_xyz": safe(reference.white_xyz) if reference is not None else None,
                "reference_labs": safe(reference.labs) if reference is not None else None,
                "neutral_sequence": list(neutral_ids),
                "delta_e_bars": bars,
                "oecf_current": points,
                "oecf_baseline": deepcopy(getattr(win, "_tone_baseline_points", None))
                if win is not None
                else None,
                "wb_current": wb,
                "wb_baseline": baseline_wb,
                "oecf_diagnosis": safe(win.oecf_tab._last_diagnosis) if win is not None else None,
                "wb_diagnosis": safe(win.wb_tab._last_diagnosis) if win is not None else None,
                "display_cards": (
                    {
                        key: [
                            {"label": c.title_label.text(), "value": c.value_label.text()}
                            for c in tab.cards
                        ]
                        for key, tab in (
                            ("delta_e", win.delta_tab),
                            ("oecf", win.oecf_tab),
                            ("wb", win.wb_tab),
                            ("lca", win.lca_tab),
                        )
                    }
                    if win is not None
                    else None
                ),
                "wb_evidence": deepcopy(self.session.chart_wb_evidence),
                "tone_evidence": deepcopy(self.session.chart_tone_evidence),
                "wb_applied": self.session.chart_neutral is not None,
                "tone_applied": self.session.chart_tone_nodes is not None
                or self.session.chart_exposure_gain is not None,
                "chart_tone_nodes": deepcopy(self.session.chart_tone_nodes),
                "chart_exposure_gain": self.session.chart_exposure_gain,
                "qualification": "preview_superpixel; a missing reference is expressed as null",
            },
        )

    def get_chart_regions(self, *, include_masks: bool = False) -> dict[str, Any]:
        """Return current chart geometry; masks are optional bounded packed bits."""
        win = self._window()
        regions = win._chart_patches if win is not None else self._headless_patches
        if not regions:
            raise McpPreconditionError(
                "No chart is placed.", stage="chart", missing_prerequisite="chart_roi"
            )
        chart_id = (
            win.chart_controls.chart_combo.currentData()
            if win is not None
            else self._headless_chart_id
        )
        chart = next((c for c in self._get_catalog().charts if c.id == chart_id), None)
        neutral_ids = frozenset(chart.neutral_sequence if chart is not None else ())
        total = sum(p.raw_selection.size for p in regions if p.raw_selection is not None)
        if include_masks and total > 4_000_000:
            raise McpParameterError(
                "The masks exceed the budget of 4 million samples.", parameter="include_masks"
            )
        items = []
        for p in regions:
            mask = p.raw_selection
            data = {
                "patch_id": p.patch_id,
                "catalog_neutral": p.patch_id in neutral_ids,
                "raw_bounds": [p.raw.x0, p.raw.y0, p.raw.x1, p.raw.y1],
                "preview_bounds": [p.preview.x0, p.preview.y0, p.preview.x1, p.preview.y1],
                "polygon_preview": [list(point) for point in p.polygon],
                "sampling_polygon_preview": [list(point) for point in p.sampling_polygon],
                "mask_shape": list(mask.shape) if mask is not None else None,
                "mask_sha256": hashlib.sha256(np.ascontiguousarray(mask).tobytes()).hexdigest()
                if mask is not None
                else None,
            }
            if include_masks and mask is not None:
                data["mask_packed_base64"] = base64.b64encode(
                    np.packbits(mask.ravel(), bitorder="big").tobytes()
                ).decode("ascii")
                data["mask_encoding"] = "numpy.packbits_row_major_big"
            items.append(data)
        return self._envelope(
            action="get_chart_regions",
            stage="chart",
            summary="Chart geometry.",
            data={
                "chart_id": chart_id,
                "orientation": self._chart_orientation(),
                "capture_sha256": self.session.inspection.file_sha256
                if self.session.inspection
                else None,
                "raw_coordinate_system": "RAW_VISIBLE",
                "preview_coordinate_system": "SUPERPIXEL_PREVIEW",
                "regions": items,
            },
        )

    def evaluate_noise_chart(self, *, baseline_only: bool = False) -> dict[str, Any]:
        """Start the same asynchronous local chart evaluation used by the GUI."""
        with self._noise_lock:
            return self._evaluate_noise_chart_locked(baseline_only=baseline_only)

    def _evaluate_noise_chart_locked(self, *, baseline_only: bool = False) -> dict[str, Any]:
        win = self._window()
        if win is None:
            from scientific_raw.execution.cancellation import CancellationToken
            from scientific_raw.gui.state import noise_options_from_parameters
            from scientific_raw.noise.chart_evaluation import evaluate_chart_frame

            frame, pattern = (
                self.preview_service._cached_frame,
                self.preview_service._cached_pattern,
            )
            if (
                self._headless_measurements is None
                or not self._headless_neutral_ids
                or frame is None
                or pattern is None
            ):
                raise McpPreconditionError(
                    "First place and measure a chart with a neutral scale.",
                    stage="noise",
                    missing_prerequisite="neutral_chart_measurements",
                )
            options = None if baseline_only else noise_options_from_parameters(self.session.params)
            if not baseline_only and options is None:
                raise McpPreconditionError(
                    "Noise reduction applies only in standard (Fine Tuning) mode.",
                    stage="noise",
                    missing_prerequisite="calibrated_mode",
                )
            task_id = self.session.tasks.begin("Evaluating chart noise", origin="mcp")
            if task_id is None:
                raise ScientificRawMcpError(
                    "A task is in progress; wait for it to finish.",
                    code="TASK_BUSY",
                    stage="noise",
                    details={"active": self.session.tasks.snapshot()["active"]},
                )
            try:
                self._invalidate_headless_noise()
                generation = self._headless_noise_generation
                token = self._headless_noise_token = CancellationToken()
                self.session.tasks.bind(task_id, token)
                by_id = {p.patch_id: p for p in self._headless_patches}
                regions = tuple(
                    deepcopy(by_id[i]) for i in self._headless_neutral_ids if i in by_id
                )
                manifest_path = self.session.manifest_path
                recipe_authorization = deepcopy(self.session.recipe_authorization)
                self.session.noise_analysis_status = "running"
                self.session.noise_analysis_context = {
                    "capture_sha256": frame.source_sha256,
                    "manifest_sha256": (
                        self.session.calibration.manifest_sha256
                        if self.session.calibration
                        else None
                    ),
                    "chart_id": self._headless_chart_id,
                    "neutral_sequence": list(self._headless_neutral_ids),
                    "noise_revision": self.session.noise_revision,
                    "baseline_only": baseline_only,
                    "options": deepcopy(options),
                    "regions": [
                        {
                            "patch_id": p.patch_id,
                            "bounds_raw": [p.raw.x0, p.raw.y0, p.raw.x1, p.raw.y1],
                            "mask_sha256": hashlib.sha256(
                                np.ascontiguousarray(p.raw_selection).tobytes()
                            ).hexdigest()
                            if p.raw_selection is not None
                            else None,
                        }
                        for p in regions
                    ],
                }
            except BaseException as exc:
                self.session.noise_analysis_status = "error"
                self.session.tasks.finish(task_id, error=str(exc))
                raise

            def work() -> None:
                task_error = None
                try:
                    result = evaluate_chart_frame(
                        frame,
                        pattern,
                        regions,
                        manifest_path,
                        options,
                        cancelled=token.is_cancelled,
                        **(
                            {"recipe_authorization": recipe_authorization}
                            if recipe_authorization
                            else {}
                        ),
                    )
                except Exception as exc:
                    task_error = str(exc)
                    with self._noise_lock:
                        if (
                            generation == self._headless_noise_generation
                            and not token.is_cancelled()
                        ):
                            self.session.noise_analysis_error = str(exc)
                            self.session.noise_analysis_status = "error"
                else:
                    with self._noise_lock:
                        if (
                            generation == self._headless_noise_generation
                            and not token.is_cancelled()
                        ):
                            self.session.noise_analysis = result
                            self.session.noise_analysis_status = "completed"
                finally:
                    cancelled = token.is_cancelled()
                    self.session.tasks.finish(
                        task_id,
                        status="cancelled" if cancelled else None,
                        error=task_error or ("Cancelled" if cancelled else None),
                    )

            try:
                threading.Thread(target=work, daemon=True, name="mcp-noise-chart").start()
            except BaseException as exc:
                self.session.noise_analysis_status = "error"
                self.session.tasks.finish(task_id, error=str(exc))
                raise
            return self.get_noise_diagnostics()
        if not win._has_chart_measurements or not getattr(win, "_noise_neutral_ids", ()):
            raise McpPreconditionError(
                "First place and measure a chart with a neutral scale.",
                stage="noise",
                missing_prerequisite="neutral_chart_measurements",
            )
        win._evaluate_noise_chart(baseline_only=baseline_only, origin="mcp")
        return self.get_noise_diagnostics()

    def get_noise_diagnostics(self) -> dict[str, Any]:
        """Return the unrounded shared result, context and asynchronous status."""
        with self._noise_lock:
            status = getattr(self.session, "noise_analysis_status", "unavailable")
            error = getattr(self.session, "noise_analysis_error", None)
            context = deepcopy(getattr(self.session, "noise_analysis_context", None))
            result = deepcopy(getattr(self.session, "noise_analysis", None))
        return self._envelope(
            action="get_noise_diagnostics",
            stage="noise",
            summary=f"Noise evaluation: {status}.",
            data={
                "status": status,
                "error": error,
                "context": context,
                "result": result,
            },
        )

    def cancel_noise_chart(self) -> dict[str, Any]:
        win = self._window()
        if win is None:
            with self._noise_lock:
                running = self.session.noise_analysis_status == "running"
                if running and self._headless_noise_token is not None:
                    self._headless_noise_token.cancel()
                    self._headless_noise_generation += 1
                    self.session.noise_analysis_status = "cancelled"
                    self.session.noise_analysis = None
            return self._envelope(
                action="cancel_noise_chart",
                stage="noise",
                summary="Noise cancellation.",
                data={"cancelled": running, "status": self.session.noise_analysis_status},
            )
        running = self.session.noise_analysis_status == "running"
        if running and win._noise_token is not None:
            win._noise_token.cancel()
            win._noise_generation += 1
            self.session.noise_analysis_status = "cancelled"
            self.session.noise_analysis = None
            win.noise_tab.clear_noise("Noise evaluation cancelled.")
        return self._envelope(
            action="cancel_noise_chart",
            stage="noise",
            summary="Noise cancellation.",
            data={"cancelled": running, "status": self.session.noise_analysis_status},
        )

    def list_chart_catalog(self) -> dict[str, Any]:
        """Return available charts from the internal card catalog."""
        catalog = self._get_catalog()
        charts = [
            {
                "id": c.id,
                "label": c.label,
                "revision": c.revision,
                "analyses": list(c.analyses),
                "aspect_ratio": c.aspect_ratio,
                "rotation_allowed": c.rotation_allowed,
                "fixed_aspect_ratio": c.fixed_aspect_ratio,
                "neutral_sequence": list(c.neutral_sequence),
            }
            for c in catalog.charts
        ]
        return self._envelope(
            action="list_chart_catalog",
            stage="chart",
            summary=f"Chart catalog loaded ({len(charts)} entries).",
            data={"version": catalog.version, "sha256": catalog.sha256, "charts": charts},
        )

    def _chart_orientation(self) -> int:
        win = self._window()
        return win.chart_controls.orientation() if win is not None else self._headless_orientation

    def select_chart_and_place_roi(
        self,
        *,
        chart_id: str | None = None,
        auto_detect: bool = False,
        corners: list[list[float]] | None = None,
        angle: float | None = None,
        orientation: int | None = None,
    ) -> dict[str, Any]:
        """Select a chart from catalog and place or auto-detect its ROI."""
        win = self._window()
        catalog = self._get_catalog()
        resolved_id = chart_id
        if resolved_id is None:
            resolved_id = (
                win.chart_controls.chart_combo.currentData()
                if win is not None
                else self._headless_chart_id
            )
        if not resolved_id:
            if auto_detect:
                resolved_id = "classic"
            else:
                raise McpPreconditionError(
                    "Select a 'chart_id' from the catalog before placing the chart.",
                    stage="chart",
                    missing_prerequisite="chart_id",
                )

        chart = next((c for c in catalog.charts if c.id == resolved_id), None)
        if chart is None:
            raise McpParameterError(
                f"Unknown chart '{resolved_id}'.",
                stage="chart",
                parameter="chart_id",
                allowed=[c.id for c in catalog.charts],
            )
        if orientation is not None and orientation not in CHART_ORIENTATIONS:
            raise McpParameterError(
                f"Invalid orientation '{orientation}'.",
                stage="chart",
                parameter="orientation",
                allowed=list(CHART_ORIENTATIONS),
            )
        previous_chart_id = (
            win.chart_controls.chart_combo.currentData()
            if win is not None
            else self._headless_chart_id
        )
        previous_orientation = self._chart_orientation()
        # Orientation alone rotates the ROI already placed instead of replacing it.
        rotate_only = (
            orientation is not None
            and corners is None
            and angle is None
            and not auto_detect
            and previous_chart_id == resolved_id
            and (
                win.preview_canvas.chart_roi is not None
                if win is not None
                else bool(self._headless_patches) and self._headless_corners is not None
            )
        )
        self._headless_chart_id = resolved_id
        if win is not None:
            idx = win.chart_controls.chart_combo.findData(resolved_id)
            if idx >= 0:
                win.chart_controls.chart_combo.setCurrentIndex(idx)
            if orientation is not None:
                win.chart_controls.set_orientation(orientation)
        elif orientation is not None:
            self._headless_orientation = orientation

        preview = win._latest_preview if win is not None else self._headless_preview
        if preview is None:
            if self.session.raw_path is not None and win is None:
                self.render_preview()
                preview = win._latest_preview if win is not None else self._headless_preview
            if preview is None:
                raise McpPreconditionError(
                    "A loaded preview is required before placing or detecting the chart.",
                    stage="chart",
                    missing_prerequisite="preview",
                )

        img_shape = (int(preview.display_rgb_u8.shape[0]), int(preview.display_rgb_u8.shape[1]))
        detected_corners: list[list[float]] | None = corners
        if auto_detect:
            if resolved_id != "classic":
                raise McpParameterError(
                    "Automatic detection is only available for 'classic' (ColorChecker Classic).",
                    stage="chart",
                    parameter="chart_id",
                    allowed=["classic"],
                )
            if win is not None:
                task_id = win._auto_detect_chart(origin="mcp", angle=angle)
                if task_id is None:
                    raise McpPreconditionError(
                        "The chart detection could not be started.",
                        stage="chart",
                        missing_prerequisite="preview_and_chart",
                    )
                return self._envelope(
                    action="select_chart_and_place_roi",
                    stage="chart",
                    summary="Chart detection started.",
                    data={
                        "status": "running",
                        "task_id": task_id,
                        "result_tool": "get_chart_regions",
                    },
                )
            candidates = detect_colour_checker_classic(preview.display_rgb_u8, chart_id=resolved_id)
            if len(candidates) != 1:
                raise McpPreconditionError(
                    f"Automatic detection found {len(candidates)} charts (1 expected).",
                    stage="chart",
                    missing_prerequisite="manual_roi_placement",
                )
            ordered = capture_framing(
                self.session.inspection, self.session.params.rotate_quarter_turns
            ).order_quad(candidates[0].corners, img_shape[1], img_shape[0])
            detected_corners = [[float(x), float(y)] for x, y in ordered]
            self._headless_orientation = fit_detected_orientation(
                preview.display_rgb_u8,
                ordered,
                chart.sample_pattern,
                neutral_patch_ids(chart, ()),
                chart.aspect_ratio,
                self._headless_orientation,
            )

        if win is not None:
            if rotate_only:
                pass  # the orientation selector already re-assigned the patches
            elif detected_corners is not None:
                win.preview_canvas.place_chart_roi_from_corners(
                    np.asarray(detected_corners, dtype=np.float64),
                    rotation_allowed=chart.rotation_allowed,
                )
            else:
                win.preview_canvas.place_chart_roi(chart.aspect_ratio, chart.rotation_allowed)
            if angle is not None and win.preview_canvas.chart_roi is not None:
                win.preview_canvas.chart_roi.setAngle(
                    win.preview_canvas.framing.sensor_angle(float(angle)), finish=True
                )
            patches = win._chart_patches
        else:
            current = self._headless_orientation
            framing = capture_framing(
                self.session.inspection, self.session.params.rotate_quarter_turns
            )
            if rotate_only:
                points = self._headless_corners
                width, height = (float(np.linalg.norm(points[i] - points[0])) for i in (1, 2))
                if (previous_orientation - current) % 180 and footprint_needs_transpose(
                    width, height, chart.aspect_ratio, current
                ):
                    points = transpose_corners(points)
            else:
                if detected_corners is None:
                    height, width = img_shape
                    w, h = framing.output_size(width, height)  # upright as seen, like the GUI
                    ratio = oriented_aspect_ratio(chart.aspect_ratio or 1.5, current)
                    roi_w = min(w * 0.5, h * 0.5 * ratio)
                    roi_h = roi_w / ratio
                    x0 = (w - roi_w) / 2.0
                    y0 = (h - roi_h) / 2.0
                    shown = [(x0, y0), (x0 + roi_w, y0), (x0, y0 + roi_h)]
                    points = framing.to_sensor(shown, width, height)
                else:
                    points = np.asarray(detected_corners, dtype=np.float64)[[0, 1, 3]]
                if angle is not None:
                    # Same convention as the GUI ROI: rotate about its origin.
                    pivot = points[1 if framing.mirrored else 0]
                    rad = np.radians(-float(angle) if framing.mirrored else float(angle))
                    turn = np.array([[np.cos(rad), -np.sin(rad)], [np.sin(rad), np.cos(rad)]])
                    points = pivot + (points - pivot) @ turn.T
            patches = rotated_chart_regions(
                chart.sample_pattern, points, img_shape, orientation=current
            )
            self._headless_corners = points
            self._headless_patches = patches
            self._headless_measurements = None
            self._headless_reference = None
            self._headless_neutral_ids = ()
            self._invalidate_headless_noise()

        return self._envelope(
            action="select_chart_and_place_roi",
            stage="chart",
            summary=f"Chart '{resolved_id}' placed with {len(patches)} patches.",
            data={
                "chart_id": resolved_id,
                "patch_count": len(patches),
                "patch_ids": [p.patch_id for p in patches],
                "auto_detected": auto_detect,
                "orientation": self._chart_orientation(),
            },
        )

    def load_cgats_reference(
        self, *, cgats_path: str | None = None, use_manifest: bool = False
    ) -> dict[str, Any]:
        """Load a CGATS reference file or switch back to the JSON calibration manifest reference."""
        win = self._window()
        if use_manifest or cgats_path is None:
            self._headless_cgats_path = None
            self._headless_cgats_table = None
            if win is not None:
                win.chart_controls._use_manifest()
            else:
                self._headless_measurements = None
                self._headless_reference = None
                self._headless_neutral_ids = ()
                self._invalidate_headless_noise()
            return self._envelope(
                action="load_cgats_reference",
                stage="chart",
                summary="Reference set to the calibration JSON.",
                data={"source": "manifest"},
            )

        path = Path(cgats_path)
        if not path.is_file():
            raise McpParameterError(
                f"The CGATS file does not exist: '{path}'.",
                stage="chart",
                parameter="cgats_path",
            )
        try:
            table = read_cgats(path)
        except (OSError, ValueError, UnicodeError) as exc:
            raise McpParameterError(
                f"Invalid CGATS: {exc}", stage="chart", parameter="cgats_path"
            ) from exc

        self._headless_cgats_path = path
        self._headless_cgats_table = table
        if win is not None:
            win.chart_controls.cgats_path = path
            win.chart_controls.cgats_table = table
            win.chart_controls._update_reference_style()
            win.chart_controls.reference_changed.emit()
        else:
            self._headless_measurements = None
            self._headless_reference = None
            self._headless_neutral_ids = ()
            self._invalidate_headless_noise()

        return self._envelope(
            action="load_cgats_reference",
            stage="chart",
            summary=f"CGATS reference '{path.name}' loaded ({len(table.rows)} rows).",
            data={"source": "cgats", "cgats_path": str(path), "rows": len(table.rows)},
        )

    def measure_chart_cfa(
        self,
        *,
        color_space: Literal["srgb", "adobe_rgb", "prophoto"] | None = None,
        switch_tab: bool = True,
    ) -> dict[str, Any]:
        """Measure CFA patch DN and preview Lab/Delta-E00 across placed chart regions."""
        win = self._window()
        if color_space is not None:
            if color_space not in ("srgb", "adobe_rgb", "prophoto"):
                raise McpParameterError(
                    "Invalid measurement color_space.",
                    stage="chart",
                    parameter="color_space",
                    allowed=["srgb", "adobe_rgb", "prophoto"],
                )
            self._headless_color_space = color_space
            if win is not None:
                idx = win.measurements_table.color_space.findData(color_space)
                if idx >= 0:
                    win.measurements_table.color_space.setCurrentIndex(idx)

        if win is not None:
            if (
                not win._chart_patches
                or win.preview_service._cached_frame is None
                or win.preview_service._cached_pattern is None
                or win._latest_preview is None
            ):
                raise McpPreconditionError(
                    "Load a RAW, build a preview and place the chart before measuring the CFA.",
                    stage="chart",
                    missing_prerequisite="chart_patches_and_preview",
                )
            task_id = win._start_chart_measurement(switch_tab=switch_tab, origin="mcp")
            if task_id is None:
                raise McpPreconditionError(
                    "The measurement could not be started.",
                    stage="chart",
                    missing_prerequisite="measurement_ready",
                )
            return self._envelope(
                action="measure_chart_cfa",
                stage="chart",
                summary="Measurement started.",
                data={
                    "status": "running",
                    "task_id": task_id,
                    "result_tool": "get_chart_measurements",
                },
            )

        # Headless measurement fallback
        frame = self.preview_service._cached_frame
        pattern = self.preview_service._cached_pattern
        preview = self._headless_preview
        patches = self._headless_patches
        if not patches or frame is None or pattern is None or preview is None:
            raise McpPreconditionError(
                "Load a RAW, build a preview and place the chart before measuring the CFA.",
                stage="chart",
                missing_prerequisite="chart_patches_and_preview",
            )
        invalid = frame.buffer.masks.invalid if frame.buffer.masks is not None else None
        measurements: list[tuple[str, dict[str, Any], dict[str, Any]]] = [
            (
                p.patch_id,
                measure_cfa(frame.buffer.data, pattern, p.raw, invalid, p.raw_selection),
                preview_patch_color(
                    preview.linear_rgb,
                    p,
                    calibrated_rgb=preview.calibrated_rgb,
                    color_space=self._headless_color_space,
                    invalid_mask=invalid,
                ),
            )
            for p in patches
        ]
        from scientific_raw.provenance.develop_recipe import has_cal

        reference: LabReference | None = None
        if preview.calibrated_rgb and self._headless_chart_id:
            if self._headless_cgats_table is not None:
                reference = cgats_reference(self._headless_cgats_table, self._headless_chart_id)
            elif has_cal(self.session.manifest_path):
                reference = manifest_reference(self.session.manifest_path, self._headless_chart_id)
            if reference is not None:
                for ident, _, color in measurements:
                    if color.get("xyz_d50") is not None:
                        color["lab"] = xyz_to_lab(color["xyz_d50"], reference.white_xyz)
                        if ident in reference.labs:
                            color["delta_e"] = delta_e_for_xyz(
                                color["xyz_d50"], reference.labs[ident], reference.white_xyz
                            )
        catalog = self._get_catalog()
        chart = next((c for c in catalog.charts if c.id == self._headless_chart_id), None)
        neutral_ids = neutral_patch_ids(chart, tuple(p.patch_id for p in patches)) if chart else ()
        self._headless_measurements = measurements
        self._invalidate_headless_noise()
        self._headless_reference = reference
        self._headless_neutral_ids = neutral_ids
        return self.get_chart_measurements()

    def get_chart_measurements(self) -> dict[str, Any]:
        """Return serialized chart CFA/Lab/Delta-E00 measurements from active session."""
        active = self.session.tasks.snapshot()["active"]
        if active is not None and active["kind"] == CHART_MEASURE:
            raise ScientificRawMcpError(
                "The chart measurement is in progress.",
                code="TASK_BUSY",
                stage="chart",
                details={"active": active},
            )
        win = self._window()
        if win is not None:
            cal_inputs = win._calibration_inputs
            if cal_inputs is None:
                raise McpPreconditionError(
                    "There are no active chart measurements; run measure_chart_cfa first.",
                    stage="chart",
                    missing_prerequisite="chart_measurements",
                )
            measurements, reference, neutral_ids = cal_inputs
        else:
            if self._headless_measurements is None:
                raise McpPreconditionError(
                    "There are no active chart measurements; run measure_chart_cfa first.",
                    stage="chart",
                    missing_prerequisite="chart_measurements",
                )
            measurements = self._headless_measurements
            reference = self._headless_reference
            neutral_ids = self._headless_neutral_ids

        rows: list[dict[str, Any]] = []
        errors: list[float] = []
        patch_regions = {
            p.patch_id: p
            for p in (win._chart_patches if win is not None else self._headless_patches)
        }
        for ident, raw_stats, color in measurements:
            de = color.get("delta_e")
            if de is not None:
                errors.append(float(de))
            lab_val = color.get("lab")
            rgb_val = color.get("rgb")
            xyz_val = color.get("xyz_d50")
            rows.append(
                {
                    "patch_id": ident,
                    "dn_means": {
                        c: (
                            float(raw_stats[c]["mean"])
                            if raw_stats[c]["mean"] is not None
                            else None
                        )
                        for c in ("R", "G1", "G2", "B")
                        if c in raw_stats
                    },
                    "cfa_statistics": {
                        c: {
                            "mean_dn": float(raw_stats[c]["mean"])
                            if raw_stats[c]["mean"] is not None
                            else None,
                            "std_dn": float(raw_stats[c]["std"])
                            if raw_stats[c]["std"] is not None
                            else None,
                            "count_total": int(raw_stats[c]["count_total"]),
                            "count_valid": int(raw_stats[c]["count_valid"]),
                            "count_excluded": int(
                                raw_stats[c]["count_total"] - raw_stats[c]["count_valid"]
                            ),
                            "saturated_count": None,
                        }
                        for c in ("R", "G1", "G2", "B")
                        if c in raw_stats
                    },
                    "is_neutral": ident in neutral_ids,
                    "raw_region": (
                        [
                            patch_regions[ident].raw.x0,
                            patch_regions[ident].raw.y0,
                            patch_regions[ident].raw.x1,
                            patch_regions[ident].raw.y1,
                        ]
                        if ident in patch_regions
                        else None
                    ),
                    "raw_selection_sha256": (
                        hashlib.sha256(
                            np.ascontiguousarray(patch_regions[ident].raw_selection).tobytes()
                        ).hexdigest()
                        if ident in patch_regions and patch_regions[ident].raw_selection is not None
                        else None
                    ),
                    "rgb": [float(v) for v in rgb_val] if rgb_val is not None else None,
                    "xyz_d50": [float(v) for v in xyz_val] if xyz_val is not None else None,
                    "lab": [float(v) for v in lab_val] if lab_val is not None else None,
                    "delta_e": float(de) if de is not None else None,
                    "cell_count": int(color.get("count", 0)),
                }
            )

        de_summary: dict[str, Any] | None = None
        if errors:
            de_summary = {
                "matched_patches": len(errors),
                "total_patches": len(rows),
                "mean": float(np.mean(errors)),
                "median": float(np.median(errors)),
                "p95": float(np.percentile(errors, 95)),
                "max": float(np.max(errors)),
                "min": float(np.min(errors)),
            }

        return self._envelope(
            action="get_chart_measurements",
            stage="chart",
            summary=(
                f"{len(rows)} patches measured"
                + (f", ΔE00 medio={de_summary['mean']:.3f}" if de_summary else "")
                + "."
            ),
            data={
                "patch_count": len(rows),
                "capture_sha256": self.session.inspection.file_sha256
                if self.session.inspection
                else None,
                "manifest_sha256": self.session.calibration.manifest_sha256
                if self.session.calibration
                else None,
                "neutral_sequence": list(neutral_ids),
                "reference_description": reference.description if reference is not None else None,
                "cfa_statistics_note": "Invalid samples excluded; saturation is not counted by this measurement.",
                "delta_e_summary": de_summary,
                "patches": rows,
            },
        )

    def get_chart_diagnostics(self) -> dict[str, Any]:
        """Return current chart candidates and their evidence after the worker finishes."""
        win = self._window()
        if win is None:
            raise McpPreconditionError(
                "The diagnostics require a GUI session.",
                stage="chart",
                missing_prerequisite="gui_session",
            )
        active = self.session.tasks.snapshot()["active"]
        if active is not None:
            return self._envelope(
                action="get_chart_diagnostics",
                stage="chart",
                summary="Task in progress.",
                data={"status": "running", "task": active},
            )
        tone = win._tone_candidate
        if isinstance(tone, ExposureDiagnostic):
            tone_value = {"type": "scalar_gain", "gain": float(tone.gain)}
        elif tone is not None:
            tone_value = {
                "type": "pchip",
                "input_y": list(tone.input_y),
                "output_y": list(tone.output_y),
            }
        else:
            tone_value = None
        return self._envelope(
            action="get_chart_diagnostics",
            stage="chart",
            summary="Chart diagnostics.",
            data={
                "status": "ready",
                "wb": {
                    "candidate_neutral": list(win._wb_candidate) if win._wb_candidate else None,
                    "evidence": deepcopy(win._wb_evidence),
                    "detail": win.wb_tab.detail_label.text(),
                },
                "tone": {
                    "candidate": tone_value,
                    "evidence": deepcopy(win._tone_evidence),
                    "detail": win.oecf_tab.detail_label.text(),
                },
            },
        )

    def diagnose_chart_wb(self) -> dict[str, Any]:
        """Compute experimental chart WB candidate without applying it."""
        win = self._window()
        if win is None:
            raise McpPreconditionError(
                "The interactive WB diagnostic on the chart requires the active GUI session.",
                stage="color_wb",
                missing_prerequisite="gui_session",
            )
        if win._calibration_inputs is None:
            raise McpPreconditionError(
                "First measure the chart CFA with a compatible profile and reference.",
                stage="color_wb",
                missing_prerequisite="chart_measurements",
            )
        task_id = win._start_chart_diagnostic("wb", origin="mcp")
        if task_id is not None:
            return self._envelope(
                action="diagnose_chart_wb",
                stage="color_wb",
                summary="WB diagnostic started.",
                data={
                    "status": "running",
                    "task_id": task_id,
                    "result_tool": "get_chart_diagnostics",
                },
            )
        return self._envelope(
            action="diagnose_chart_wb",
            stage="color_wb",
            summary=(
                f"Candidato WB={list(win._wb_candidate)}"
                if win._wb_candidate is not None
                else "WB candidate not available."
            ),
            data={
                "has_candidate": win._wb_candidate is not None,
                "candidate_neutral": list(win._wb_candidate) if win._wb_candidate else None,
                "evidence": deepcopy(win._wb_evidence),
                "detail": win.wb_tab.detail_label.text(),
            },
        )

    def apply_chart_wb(self, *, apply: bool = True, reset: bool = False) -> dict[str, Any]:
        """Apply, disable, or reset the experimental chart WB candidate."""
        win = self._window()
        if win is None:
            if reset or not apply:
                self.session.chart_neutral = None
                self.session.chart_wb_evidence = None
                return self._envelope(
                    action="apply_chart_wb",
                    stage="color_wb",
                    summary="Chart WB disabled.",
                    data={"applied": False},
                )
            raise McpPreconditionError(
                "Applying a candidate WB requires a GUI session with a previous measurement.",
                stage="color_wb",
                missing_prerequisite="gui_session",
            )
        if reset:
            win._reset_chart_wb()
        else:
            if apply and self.session.params.mode != "standard":
                raise McpPreconditionError(
                    "'strict' mode is active: change 'mode' to 'standard' before applying the chart WB.",
                    stage="color_wb",
                    missing_prerequisite="mode=standard",
                    error_code=ErrorCode.CORRECTION_NOT_AUTHORIZED,
                )
            if apply and win._wb_candidate is None:
                raise McpPreconditionError(
                    "No WB candidate has been computed; run diagnose_chart_wb first.",
                    stage="color_wb",
                    missing_prerequisite="wb_candidate",
                )
            win._apply_chart_wb(apply)
        return self._envelope(
            action="apply_chart_wb",
            stage="color_wb",
            summary=f"Chart WB {'applied' if self.session.chart_neutral else 'inactive'}.",
            data={
                "applied": self.session.chart_neutral is not None,
                "chart_neutral": (
                    list(self.session.chart_neutral) if self.session.chart_neutral else None
                ),
            },
        )

    def diagnose_chart_tone(
        self, *, tone_model: Literal["pchip", "scalar_gain"] | None = None
    ) -> dict[str, Any]:
        """Compute experimental chart tonal curve or scalar gain candidate."""
        win = self._window()
        if win is None:
            raise McpPreconditionError(
                "The interactive tone diagnostic requires the active GUI session.",
                stage="tone",
                missing_prerequisite="gui_session",
            )
        if tone_model is not None:
            if tone_model not in ("pchip", "scalar_gain"):
                raise McpParameterError(
                    "Invalid tone_model.",
                    stage="tone",
                    parameter="tone_model",
                    allowed=["pchip", "scalar_gain"],
                )
        # Estimating from the chart selects the chart as tone source, replacing the profile curve.
        chart_source = tone_model or win.tone_section.chart_model()
        if win.tone_section.source() != chart_source:
            win.tone_section.set_source(chart_source)
        if win._calibration_inputs is None:
            raise McpPreconditionError(
                "First measure the chart CFA with a compatible profile and reference.",
                stage="tone",
                missing_prerequisite="chart_measurements",
            )
        task_id = win._start_chart_diagnostic("tone", origin="mcp")
        if task_id is not None:
            return self._envelope(
                action="diagnose_chart_tone",
                stage="tone",
                summary="Tone diagnostic started.",
                data={
                    "status": "running",
                    "task_id": task_id,
                    "result_tool": "get_chart_diagnostics",
                },
            )
        cand = win._tone_candidate
        cand_info: dict[str, Any] | None = None
        if isinstance(cand, ExposureDiagnostic):
            cand_info = {"type": "scalar_gain", "gain": float(cand.gain)}
        elif cand is not None:
            cand_info = {
                "type": "pchip",
                "input_y": [float(v) for v in cand.input_y],
                "output_y": [float(v) for v in cand.output_y],
            }
        return self._envelope(
            action="diagnose_chart_tone",
            stage="tone",
            summary=(
                f"Tone candidate ({cand_info['type']}) computed."
                if cand_info is not None
                else "Tone candidate not available."
            ),
            data={
                "has_candidate": cand is not None,
                "candidate": cand_info,
                "evidence": deepcopy(win._tone_evidence),
                "detail": win.oecf_tab.detail_label.text(),
            },
        )

    def apply_chart_tone(self, *, apply: bool = True, reset: bool = False) -> dict[str, Any]:
        """Apply, disable, or reset the experimental chart tonal candidate."""
        win = self._window()
        if win is None:
            if reset or not apply:
                self.session.chart_tone_nodes = None
                self.session.chart_exposure_gain = None
                self.session.chart_tone_evidence = None
                return self._envelope(
                    action="apply_chart_tone",
                    stage="tone",
                    summary="Chart tone adjustment disabled.",
                    data={"applied": False},
                )
            raise McpPreconditionError(
                "Applying a tone adjustment requires a GUI session with a previous measurement.",
                stage="tone",
                missing_prerequisite="gui_session",
            )
        if reset:
            win._reset_chart_tone()
        else:
            if apply and self.session.params.mode != "standard":
                raise McpPreconditionError(
                    "'strict' mode is active: change 'mode' to 'standard' before applying the tone adjustment.",
                    stage="tone",
                    missing_prerequisite="mode=standard",
                    error_code=ErrorCode.CORRECTION_NOT_AUTHORIZED,
                )
            if apply and win._tone_candidate is None:
                raise McpPreconditionError(
                    "No tone candidate has been computed; run diagnose_chart_tone first.",
                    stage="tone",
                    missing_prerequisite="tone_candidate",
                )
            win._apply_chart_tone(apply)
        applied = (
            self.session.chart_tone_nodes is not None
            or self.session.chart_exposure_gain is not None
        )
        return self._envelope(
            action="apply_chart_tone",
            stage="tone",
            summary=f"Tone adjustment {'applied' if applied else 'inactive'}.",
            data={
                "applied": applied,
                "chart_exposure_gain": self.session.chart_exposure_gain,
                "chart_tone_node_count": (
                    len(self.session.chart_tone_nodes[0])
                    if self.session.chart_tone_nodes is not None
                    else 0
                ),
            },
        )
