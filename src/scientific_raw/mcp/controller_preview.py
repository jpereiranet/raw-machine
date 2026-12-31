"""Agent controller: preview, HFP and sharpness loupe."""

from __future__ import annotations

import base64
import io
from copy import deepcopy
from dataclasses import asdict
from typing import TYPE_CHECKING, Any

import numpy as np

from scientific_raw.color.icc import standard_profile
from scientific_raw.core.crop import crop_from_parameters, pixel_rect
from scientific_raw.core.errors import ScientificRawError
from scientific_raw.core.framing import capture_framing
from scientific_raw.execution.device import (
    compute_device,
)
from scientific_raw.execution.tasks import (
    PREVIEW,
)
from scientific_raw.mcp.exceptions import (
    McpParameterError,
    McpPreconditionError,
    ScientificRawMcpError,
)
from scientific_raw.measurement.chart_geometry import (
    PatchRegion,
)
from scientific_raw.measurement.color_readings import preview_patch_color
from scientific_raw.measurement.regions import measure_cfa

if TYPE_CHECKING:
    pass
from scientific_raw.mcp.controller_attributes import ControllerAttributes


def _lca_status(preview: Any) -> dict[str, Any] | None:
    """Short form of the aberration diagnostic; get_lca_diagnostics has all of it."""
    diagnostics = getattr(preview, "lca_diagnostics", None)
    if diagnostics is None:
        return None
    return {
        "status": diagnostics.get("status"),
        "in_image": bool(diagnostics.get("in_image", diagnostics.get("applied"))),
    }


class PreviewTools(ControllerAttributes):
    """Agent controller: preview, HFP and sharpness loupe."""

    def _framing_data(self, width: int, height: int) -> dict[str, Any]:
        """How the GUI and the exports frame an image whose coordinates are the sensor ones."""
        turns = self.session.params.rotate_quarter_turns
        crop = crop_from_parameters(self.session.params)
        framing = capture_framing(self.session.inspection, turns).cropped(crop)
        geometry = getattr(self.session.inspection, "geometry", None)
        return {
            **framing.describe(),
            "rotate_quarter_turns": turns,
            "coordinates_and_images": "sensor",
            "upright_size": [round(v) for v in framing.output_size(width, height)],
            # x0, y0, width, height in pixels of the full sensor image
            "crop_sensor_pixels": None
            if framing.crop is None or geometry is None
            else list(pixel_rect(framing.crop, geometry.visible_size)),
        }

    def _kept_fractions(self, preview: Any) -> tuple[float, float]:
        """Clipping fractions of what the crop keeps, as the window histogram counts them."""
        from scientific_raw.gui.preview_service import kept_statistics

        crop = crop_from_parameters(self.session.params)
        if crop is None:
            return float(preview.below_zero_fraction), float(preview.above_one_fraction)
        _, _, below, above = kept_statistics(preview, crop)
        return float(below), float(above)

    def render_high_fidelity_preview(self) -> dict[str, Any]:
        from scientific_raw.gui.hfp_service import capture_hfp_request, render_hfp_with_fallback

        try:
            request = capture_hfp_request(self.session)
            win = self._window()
            if win is not None:
                if win._hfp_running:
                    raise ValueError("A High-Fidelity Preview is already running")
                win._start_hfp()
                result = self.get_high_fidelity_preview()
                result["action"] = "render_high_fidelity_preview"
                return result
            revision = self.session.noise_revision
            outcome = render_hfp_with_fallback(request, self.session.scratch)
            self._headless_hfp_diagnostic = outcome if isinstance(outcome, dict) else None
            if not isinstance(outcome, dict):
                self._headless_hfp = outcome
            self._headless_hfp_revision = revision
            result = self.get_high_fidelity_preview()
            result["action"] = "render_high_fidelity_preview"
            return result
        except (OSError, ValueError, ScientificRawError) as exc:
            raise ScientificRawMcpError(str(exc), code="HFP_ERROR", stage="preview") from exc

    def get_high_fidelity_preview(
        self, *, include_image: bool = False, max_dimension: int = 1024
    ) -> dict[str, Any]:
        win = self._window()
        result = win._hfp_result if win is not None else self._headless_hfp
        running = bool(win is not None and win._hfp_running)
        stale = (
            bool(win._hfp_stale)
            if win is not None
            else (result is not None and self._headless_hfp_revision != self.session.noise_revision)
        )
        diagnostic = win._hfp_diagnostic if win is not None else self._headless_hfp_diagnostic
        error = (
            win._hfp_error_message
            if win is not None
            else (diagnostic["message"] if diagnostic else None)
        )
        if diagnostic is not None:
            stale = result is not None
        data: dict[str, Any] = {
            "status": "running"
            if running
            else "error"
            if error
            else "stale"
            if stale
            else "ready"
            if result is not None
            else "unavailable",
            "error": error,
            "diagnostic": diagnostic,
            "image": None,
        }
        if result is not None:
            data.update(result.metadata)
            data["histogram"] = {**result.histogram, "stale": stale}
            if include_image:
                from PIL import Image

                image = Image.fromarray(result.image)
                image.thumbnail((max_dimension, max_dimension))
                output = io.BytesIO()
                image.save(output, format="PNG", icc_profile=standard_profile("srgb", "trc").data)
                data["image"] = {
                    "mime_type": "image/png",
                    "width": image.width,
                    "height": image.height,
                    "base64": base64.b64encode(output.getvalue()).decode("ascii"),
                }
        return self._envelope(
            action="get_high_fidelity_preview", stage="preview", summary="HFP status", data=data
        )

    def _discard_headless_loupe(self) -> None:
        if self._headless_loupe is not None:
            self._headless_loupe.close()
            self._headless_loupe = None

    def render_sharpness_loupe(
        self,
        *,
        x: int | None = None,
        y: int | None = None,
        size: int = 512,
        original: bool = False,
        include_image: bool = True,
    ) -> dict[str, Any]:
        """One crop of the export development with the session's sharpening, at 100 %."""
        from scientific_raw.detail.loupe import (
            build_loupe_base,
            loupe_request_from_state,
            to_display,
        )
        from scientific_raw.detail.sharpen import SharpenSettings

        def answer(
            status: str, data: dict[str, Any], warnings: tuple[str, ...] = ()
        ) -> dict[str, Any]:
            return self._envelope(
                action="render_sharpness_loupe",
                stage="detail",
                summary=f"Sharpness loupe: {status}.",
                data={"status": status, **data},
                warnings=warnings,
            )

        try:
            request = loupe_request_from_state(self.session)
            win = self._window()
            if win is not None:
                win._open_loupe()
                dialog = win.loupe_dialog
                if dialog.status == "error":
                    raise ValueError(dialog._message)
                if dialog.status != "ready" or dialog.base is None:
                    return answer("running", {"result_tool": "render_sharpness_loupe"})
                base = dialog.base
            else:
                base = self._headless_loupe
                if base is None or base.fingerprint != request.fingerprint():
                    self._discard_headless_loupe()
                    base = self._headless_loupe = build_loupe_base(request, self.session.scratch)
            p = self.session.params
            settings = SharpenSettings(
                amount=p.sharpen_amount,
                method=p.sharpen_method,
                radius=p.sharpen_radius,
                noise_threshold=p.sharpen_noise_threshold,
                halo_limit=p.sharpen_halo_limit,
            )
            box = base.box(x, y, size)
            height, width = base.size
            if original:
                xyz, diagnostics = base.original(box), None
            else:
                xyz, diagnostics = base.sharpened(box, settings)
            if win is not None:
                left, top, w, h = box
                win.loupe_dialog._center = (left + w // 2, top + h // 2)
                win.loupe_dialog.original.setChecked(original)
                win.loupe_dialog.render_crop()
            image = None
            if include_image:
                from PIL import Image

                output = io.BytesIO()
                Image.fromarray(to_display(xyz)).save(
                    output, format="PNG", icc_profile=standard_profile("srgb", "trc").data
                )
                image = {
                    "mime_type": "image/png",
                    "width": box[2],
                    "height": box[3],
                    "base64": base64.b64encode(output.getvalue()).decode("ascii"),
                }
        except InterruptedError as exc:
            raise ScientificRawMcpError(str(exc), code="LOUPE_CANCELLED", stage="detail") from exc
        except (ScientificRawError, OSError, ValueError) as exc:
            code = exc.code.value if isinstance(exc, ScientificRawError) else "LOUPE_ERROR"
            raise ScientificRawMcpError(str(exc), code=code, stage="detail") from exc
        return answer(
            "ready",
            {
                "image_size": [width, height],
                "framing": self._framing_data(width, height),
                "box": dict(zip(("left", "top", "width", "height"), box, strict=True)),
                "settings": asdict(settings),
                "original": original,
                "diagnostics": diagnostics,
                "noise_estimate": base.noise.as_dict(),
                "display": "srgb_8bit",
                "image": image,
            },
            base.warnings,
        )

    def render_preview(self) -> dict[str, Any]:
        """Compute fast float32 superpixel preview and update GUI canvas & histogram."""
        raw_path = self.session.raw_path
        if self.session.calibration_validation_pending:
            raise McpPreconditionError(
                "The calibration is pending or failed its validation.",
                stage="preview",
                missing_prerequisite="validated_calibration",
            )
        if raw_path is None:
            raise McpPreconditionError(
                "The preview cannot be built: load a RAW image first.",
                stage="preview",
                missing_prerequisite="raw_path",
            )
        win = self._window()
        if win is not None:
            win._preview_timer.stop()
            task_id = win._run_fast_preview(origin="mcp")
            if task_id is None:
                raise McpPreconditionError(
                    "The preview cannot be started yet.",
                    stage="preview",
                    missing_prerequisite="preview_ready",
                )
            return self._envelope(
                action="render_preview",
                stage="preview",
                summary="Preview started.",
                data={"status": "running", "task_id": task_id, "result_tool": "get_preview_data"},
            )
        p = self.session.params
        try:
            from scientific_raw.gui.preview_service import render_stored_preview
            from scientific_raw.gui.state import (
                lens_options_from_parameters,
                manual_lca_request,
            )

            result = render_stored_preview(
                self.preview_service,
                self.session.scratch,
                raw_path,
                manifest_path=self.session.manifest_path,
                profile_path=self.session.profile_path,
                color_source=self._color_source(),
                **(
                    {"recipe_authorization": self.session.recipe_authorization}
                    if self.session.recipe_authorization
                    else {}
                ),
                wb_mode=p.wb_mode,
                exposure_ev=p.exposure_ev,
                camera_neutral_override=self.session.chart_neutral,
                chart_tone_nodes=self.session.chart_tone_nodes,
                chart_exposure_gain=self.session.chart_exposure_gain,
                lca_enabled=p.lca_enabled,
                lca_options=manual_lca_request(p),
                lca_apply=p.aberration_apply,
                apply_hue_sat_map=p.apply_hue_sat_map,
                apply_look_table=p.apply_look_table,
                apply_tone_curve=p.apply_tone_curve,
                apply_baseline_exposure=p.apply_baseline_exposure,
                lens_options=lens_options_from_parameters(p),
                backend=compute_device(),
            )
        except (ScientificRawError, OSError, ValueError) as exc:
            raise ScientificRawMcpError(
                f"Error building the preview: {exc}", code="PREVIEW_ERROR", stage="preview"
            ) from exc

        self._headless_preview = result if self._window() is None else None
        self._notify_ui("preview_ready", {"result": result})
        h, w = result.display_rgb_u8.shape[:2]
        below, above = self._kept_fractions(result)
        return self._envelope(
            action="render_preview",
            stage="preview",
            summary=f"Fast preview built ({w}×{h} px, calibrated_rgb={result.calibrated_rgb}).",
            data={
                "width": w,
                "height": h,
                "below_zero_fraction": below,
                "above_one_fraction": above,
                "wb_applied": bool(result.wb_applied),
                "calibrated_rgb": bool(result.calibrated_rgb),
                "storage": result.storage,
                "framing": self._framing_data(w, h),
            },
        )

    def get_preview_data(
        self, *, include_image: bool = False, max_dimension: int = 1024
    ) -> dict[str, Any]:
        active = self.session.tasks.snapshot()["active"]
        if active is not None and active["kind"] == PREVIEW:
            raise ScientificRawMcpError(
                "The preview is in progress.",
                code="TASK_BUSY",
                stage="preview",
                details={"active": active},
            )
        """Return preview statistics, visible histogram curves and an optional bounded PNG."""
        if type(max_dimension) is not int or not 1 <= max_dimension <= 4096:
            raise McpParameterError(
                "max_dimension must be between 1 and 4096.", parameter="max_dimension"
            )
        win = self._window()
        preview = win._latest_preview if win is not None else self._headless_preview
        if preview is None:
            raise McpPreconditionError(
                "No preview is available.", stage="preview", missing_prerequisite="preview"
            )
        below, above = self._kept_fractions(preview)
        data: dict[str, Any] = {
            "shape": list(preview.display_rgb_u8.shape),
            "below_zero_fraction": below,  # of the part kept by the crop
            "above_one_fraction": above,
            "wb_applied": bool(preview.wb_applied),
            "calibrated_rgb": bool(preview.calibrated_rgb),
            "representation": "display_preview_superpixel",
            "framing": self._framing_data(
                preview.display_rgb_u8.shape[1], preview.display_rgb_u8.shape[0]
            ),
            "storage": getattr(preview, "storage", "memory"),
            "backend": getattr(preview, "backend", "cpu"),
            "lens_diagnostics": deepcopy(getattr(preview, "lens_diagnostics", None)),
            "lca_status": _lca_status(preview),
            "histogram": None,
            "image": None,
        }
        if win is not None:
            hist = win.histogram
            curves = {}
            for name, curve in hist._curves.items():
                x, y = curve.getData()
                if x is not None and y is not None and len(x):
                    curves[name] = {"x": np.asarray(x).tolist(), "y": np.asarray(y).tolist()}
            data["histogram"] = {
                "channel": hist.channel_combo.currentData(),
                "scale": hist.scale_combo.currentData(),
                "selected_patches": hist.scope_button.isChecked(),
                "scope": "hfp"
                if hist.hfp_button.isChecked()
                else "selection"
                if hist.scope_button.isChecked()
                else "full",
                "hfp_available": hist._hfp_histogram is not None,
                "hfp_stale": bool(win._hfp_stale) if hist._hfp_histogram is not None else None,
                "curves": curves,
                "values": "display_heights_normalized_to_peak",
            }
            data["view"] = {
                "zoom_percent": win.preview_canvas.current_zoom_percent(),
                "chart_hidden": win.chart_controls.visibility_button.isChecked(),
                "point_samples": list(win._point_samples),
            }
        if include_image:
            from PIL import Image

            image = Image.fromarray(preview.display_rgb_u8)
            image.thumbnail((max_dimension, max_dimension))
            output = io.BytesIO()
            # Without a calibration the pixels are camera RGB, which is not sRGB.
            icc = standard_profile("srgb", "trc").data if preview.calibrated_rgb else None
            image.save(output, format="PNG", icc_profile=icc)
            data["image"] = {
                "mime_type": "image/png",
                "width": image.width,
                "height": image.height,
                "base64": base64.b64encode(output.getvalue()).decode("ascii"),
            }
        return self._envelope(
            action="get_preview_data",
            stage="preview",
            summary="Preview data.",
            data=data,
            warnings=("LENS_NOT_CORRECTED",) if "error" in (data["lens_diagnostics"] or {}) else (),
        )

    def set_preview_view(
        self,
        *,
        histogram_channel: str | None = None,
        histogram_scale: str | None = None,
        selected_patches: bool | None = None,
        histogram_scope: str | None = None,
        zoom_percent: float | None = None,
        fit: bool = False,
        chart_hidden: bool | None = None,
    ) -> dict[str, Any]:
        win = self._window()
        if win is None:
            raise McpPreconditionError(
                "The visual controls require the GUI.",
                stage="preview",
                missing_prerequisite="gui_session",
            )
        hist = win.histogram
        channel_index = (
            hist.channel_combo.findData(histogram_channel) if histogram_channel is not None else -1
        )
        scale_index = (
            hist.scale_combo.findData(histogram_scale) if histogram_scale is not None else -1
        )
        if histogram_channel is not None and channel_index < 0:
            raise McpParameterError("Invalid histogram channel.", parameter="histogram_channel")
        if histogram_scale is not None and scale_index < 0:
            raise McpParameterError("Invalid histogram scale.", parameter="histogram_scale")
        if histogram_scope not in (None, "full", "selection", "hfp"):
            raise McpParameterError("Invalid histogram scope.", parameter="histogram_scope")
        if histogram_scope is not None and selected_patches is not None:
            raise McpParameterError(
                "Use histogram_scope or selected_patches, not both.", parameter="histogram_scope"
            )
        if histogram_scope == "hfp" and hist._hfp_histogram is None:
            raise McpPreconditionError(
                "Build the HFP first.", stage="preview", missing_prerequisite="hfp"
            )
        selecting_patches = histogram_scope == "selection" or selected_patches is True
        if selecting_patches and not (
            hist._patch_means or (hist._patch_samples is not None and hist._patch_samples.size)
        ):
            raise McpPreconditionError(
                "Measure the chart patches first.",
                stage="preview",
                missing_prerequisite="chart_measurements",
            )
        target_hfp = histogram_scope == "hfp" or (
            histogram_scope is None and selected_patches is None and hist.hfp_button.isChecked()
        )
        if (
            target_hfp
            and histogram_scale is not None
            and histogram_scale != hist._hfp_histogram["space"]
        ):
            raise McpParameterError(
                "The HFP scale is fixed to the export space used.", parameter="histogram_scale"
            )
        if zoom_percent is not None and (
            not np.isfinite(zoom_percent) or not 20 <= zoom_percent <= 300
        ):
            raise McpParameterError(
                "The zoom must be between 20 and 300 percent.", parameter="zoom_percent"
            )
        if fit and zoom_percent is not None:
            raise McpParameterError("Use fit or zoom_percent, not both.", parameter="zoom_percent")
        if channel_index >= 0:
            hist.channel_combo.setCurrentIndex(channel_index)
        if histogram_scope is not None or selected_patches is not None:
            scope = histogram_scope or ("selection" if selected_patches else "full")
            hist.hfp_button.setChecked(scope == "hfp")
            hist.scope_button.setChecked(scope == "selection")
        if scale_index >= 0:
            hist.scale_combo.setCurrentIndex(scale_index)
        if chart_hidden is not None:
            win.chart_controls.visibility_button.setChecked(chart_hidden)
        if fit:
            win.preview_canvas.fit_to_view()
        elif zoom_percent is not None:
            win.preview_canvas.set_zoom_percent(float(zoom_percent))
        return self._envelope(
            action="set_preview_view",
            stage="preview",
            summary="View updated.",
            data={
                "histogram_channel": hist.channel_combo.currentData(),
                "histogram_scale": hist.scale_combo.currentData(),
                "histogram_scope": "hfp"
                if hist.hfp_button.isChecked()
                else "selection"
                if hist.scope_button.isChecked()
                else "full",
                "selected_patches": hist.scope_button.isChecked(),
                "zoom_percent": win.preview_canvas.current_zoom_percent(),
                "chart_hidden": win.chart_controls.visibility_button.isChecked(),
            },
        )

    def measure_preview_point(self, *, x: int, y: int, color_space: str = "srgb") -> dict[str, Any]:
        """Measure one superpixel and its corresponding native 2×2 CFA support."""
        from scientific_raw.measurement.regions import Region

        if type(x) is not int or type(y) is not int or x < 0 or y < 0:
            raise McpParameterError("The coordinates must be non-negative integers.", parameter="x")
        if color_space not in ("srgb", "adobe_rgb", "prophoto"):
            raise McpParameterError("Invalid color space.", parameter="color_space")
        win = self._window()
        preview = win._latest_preview if win is not None else self._headless_preview
        frame, pattern = self.preview_service._cached_frame, self.preview_service._cached_pattern
        if preview is None or frame is None or pattern is None:
            raise McpPreconditionError(
                "A current RAW and preview are required.",
                stage="preview",
                missing_prerequisite="preview",
            )
        if y >= preview.linear_rgb.shape[0] or x >= preview.linear_rgb.shape[1]:
            raise McpParameterError("The point is outside the preview.", parameter="x")
        if win is not None:

            def measure_point() -> dict[str, Any]:
                region = Region(x, y, x + 1, y + 1)
                patch = PatchRegion(
                    "point", region, region.raw_support(), raw_selection=np.ones((2, 2), dtype=bool)
                )
                invalid = frame.buffer.masks.invalid if frame.buffer.masks is not None else None
                raw = measure_cfa(
                    frame.buffer.data, pattern, patch.raw, invalid, patch.raw_selection
                )
                color = preview_patch_color(
                    preview.linear_rgb,
                    patch,
                    calibrated_rgb=preview.calibrated_rgb,
                    color_space=color_space,
                    invalid_mask=invalid,
                )
                return {
                    "preview_xy": [x, y],
                    "raw_bounds": [patch.raw.x0, patch.raw.y0, patch.raw.x1, patch.raw.y1],
                    "capture_sha256": frame.source_sha256,
                    "cfa_statistics": raw,
                    "preview_color": {
                        k: (v.tolist() if isinstance(v, np.ndarray) else v)
                        for k, v in color.items()
                    },
                    "qualification": "One superpixel cell; it is not a noise measurement.",
                }

            task_id = win._start_mcp_read_task("Measuring point", measure_point)
            return self._envelope(
                action="measure_preview_point",
                stage="preview",
                summary="Measurement started.",
                data={"status": "running", "task_id": task_id, "result_tool": "get_task_status"},
            )
        region = Region(x, y, x + 1, y + 1)
        patch = PatchRegion(
            "point", region, region.raw_support(), raw_selection=np.ones((2, 2), dtype=bool)
        )
        invalid = frame.buffer.masks.invalid if frame.buffer.masks is not None else None
        raw = measure_cfa(frame.buffer.data, pattern, patch.raw, invalid, patch.raw_selection)
        color = preview_patch_color(
            preview.linear_rgb,
            patch,
            calibrated_rgb=preview.calibrated_rgb,
            color_space=color_space,
            invalid_mask=invalid,
        )
        result_color = {
            k: (v.tolist() if isinstance(v, np.ndarray) else v) for k, v in color.items()
        }
        return self._envelope(
            action="measure_preview_point",
            stage="preview",
            summary="Preview sample.",
            data={
                "preview_xy": [x, y],
                "raw_bounds": [patch.raw.x0, patch.raw.y0, patch.raw.x1, patch.raw.y1],
                "capture_sha256": frame.source_sha256,
                "cfa_statistics": raw,
                "preview_color": result_color,
                "qualification": "One superpixel cell; it is not a noise measurement.",
            },
        )
