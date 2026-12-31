"""Agent controller: session overview and processing parameters."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import asdict, replace
from typing import TYPE_CHECKING, Any

import numpy as np

from scientific_raw.calibration import CalibrationResolution
from scientific_raw.color.color_source_status import color_source_status
from scientific_raw.color.tone_source_status import active_tone_source, tone_source_status
from scientific_raw.core.crop import FRAMING_PARAMETERS, FULL, MIN_SIZE, pixel_rect
from scientific_raw.core.errors import ScientificRawError
from scientific_raw.decoders import RawInspectionReport
from scientific_raw.detail.sharpen import LIMITS as SHARPEN_LIMITS
from scientific_raw.detail.sharpen import METHODS as SHARPEN_METHODS
from scientific_raw.execution.device import (
    COMPUTE_DEVICES,
    compute_device,
    device_report,
    set_preferred_device,
)
from scientific_raw.mcp.exceptions import (
    McpParameterError,
)
from scientific_raw.mcp.session_state import (
    VALID_COLOR_SPACES,
    VALID_DEMOSAICING,
    VALID_DTYPES,
    VALID_ENCODINGS,
    VALID_LCA_DOMAINS,
    VALID_MODES,
    VALID_OUTPUT_FORMATS,
    VALID_WB_MODES,
)
from scientific_raw.noise.source_status import noise_source_status
from scientific_raw.optics.lca_manual import MANUAL_LIMIT_PX
from scientific_raw.optics.lens_manual import MANUAL_PARAMS
from scientific_raw.optics.selection import (
    ABERRATION_SOURCES,
    DISTORTION_SOURCES,
    aberration_source_parameters,
    distortion_source_parameters,
    optics_selection,
    set_optics_apply,
)
from scientific_raw.optics.source_status import lens_source_status
from scientific_raw.provenance.develop_recipe import (
    recipe_catalog_snapshot,
)
from scientific_raw.reconstruction.demosaicing.options import (
    DEMOSAIC_OPTIONS,
    check_options,
    describe_options,
    effective_options,
)

if TYPE_CHECKING:
    pass
from scientific_raw.mcp.controller_attributes import ControllerAttributes

_OPTICS_PARAMS = {
    "lca_enabled",
    "lca_method",
    "lens_enabled",
    "lens_source",
    "lens_id",
    "lens_distortion",
    "lens_tca",
    "lens_vignetting",
    "tca_source",
    "aberration_apply",
    "distortion_apply",
}


class ParameterTools(ControllerAttributes):
    """Agent controller: session overview and processing parameters."""

    def _current_calibration_summary(self) -> dict[str, Any] | None:
        cal: CalibrationResolution | None = self.session.calibration
        if cal is None:
            return None
        return cal.model_dump(mode="json")

    def _current_inspection_summary(self) -> dict[str, Any] | None:
        insp: RawInspectionReport | None = self.session.inspection
        if insp is None:
            return None
        return insp.model_dump(mode="json")

    def get_session_overview(self) -> dict[str, Any]:
        """Return a complete JSON-safe snapshot of the current Scientific RAW session."""
        win = self._window()
        params = asdict(self.session.params)
        chart_id = (
            win.chart_controls.chart_combo.currentData()
            if win is not None
            else self._headless_chart_id
        )
        cgats_path = win.chart_controls.cgats_path if win is not None else self._headless_cgats_path
        patches = win._chart_patches if win is not None else self._headless_patches
        preview = win._latest_preview if win is not None else self._headless_preview
        has_measurements = (
            bool(win._has_chart_measurements)
            if win is not None
            else self._headless_measurements is not None
        )
        has_wb_cand = (
            win._wb_candidate is not None
            if win is not None
            else self._headless_wb_candidate is not None
        )
        has_tone_cand = (
            win._tone_candidate is not None
            if win is not None
            else self._headless_tone_candidate is not None
        )
        kb_auth = (
            self.auth_manager.get_snapshot().to_dict() if self.auth_manager is not None else None
        )
        data: dict[str, Any] = {
            "gui_attached": win is not None,
            "raw_path": str(self.session.raw_path) if self.session.raw_path else None,
            "manifest_path": str(self.session.manifest_path)
            if self.session.manifest_path
            else None,
            "cal_discovery": self.session.cal_discovery,
            "task_status": self.session.tasks.snapshot(),
            "profile_path": str(self.session.profile_path) if self.session.profile_path else None,
            "inspection": self._current_inspection_summary(),
            "calibration": self._current_calibration_summary(),
            "recipe_authorization": (
                self.session.recipe_authorization.model_dump(mode="json")
                if self.session.recipe_authorization is not None
                else None
            ),
            "parameters": params,
            "preview": {
                "available": preview is not None,
                "shape": list(preview.display_rgb_u8.shape[:2]) if preview is not None else None,
                "below_zero_fraction": float(preview.below_zero_fraction) if preview else None,
                "above_one_fraction": float(preview.above_one_fraction) if preview else None,
                "wb_applied": bool(preview.wb_applied) if preview else False,
                "calibrated_rgb": bool(preview.calibrated_rgb) if preview else False,
                "lens_diagnostics": deepcopy(getattr(preview, "lens_diagnostics", None)),
                "lca_status": (getattr(preview, "lca_diagnostics", None) or {}).get("status"),
            },
            "chart": {
                "chart_id": chart_id,
                "orientation": self._chart_orientation(),
                "cgats_path": str(cgats_path) if cgats_path else None,
                "patch_count": len(patches),
                "has_measurements": has_measurements,
                "has_wb_candidate": has_wb_cand,
                "wb_applied": self.session.chart_neutral is not None,
                "chart_neutral": (
                    list(self.session.chart_neutral) if self.session.chart_neutral else None
                ),
                "has_tone_candidate": has_tone_cand,
                "tone_applied": (
                    self.session.chart_tone_nodes is not None
                    or self.session.chart_exposure_gain is not None
                ),
                "chart_exposure_gain": self.session.chart_exposure_gain,
                "chart_tone_node_count": (
                    len(self.session.chart_tone_nodes[0])
                    if self.session.chart_tone_nodes is not None
                    else 0
                ),
            },
            "last_export_report": getattr(
                self.session, "last_export_report", self._last_export_report
            ),
            "noise_analysis": {
                "status": getattr(self.session, "noise_analysis_status", "unavailable"),
                "context": deepcopy(getattr(self.session, "noise_analysis_context", None)),
            },
            "knowledge_auth": kb_auth,
        }
        raw_desc = self.session.raw_path.name if self.session.raw_path else "no RAW"
        cal_desc = (
            self.session.calibration.binding_status
            if self.session.calibration is not None
            else "no profile"
        )
        return self._envelope(
            action="get_session_overview",
            stage="session",
            summary=f"Session ({self.session.params.mode}): RAW={raw_desc}, calibration={cal_desc}.",
            data=data,
        )

    def get_parameters(self) -> dict[str, Any]:
        """Return active DevelopParameters and allowed domains."""
        return self._envelope(
            action="get_parameters",
            stage="parameters",
            summary="Active processing and export parameters.",
            data={
                "parameters": asdict(self.session.params),
                "compute": device_report(),
                "tone_source": active_tone_source(
                    self.session.params.apply_tone_curve,
                    self.session.chart_tone_nodes,
                    self.session.chart_exposure_gain,
                ),
                "tone_sources": tone_source_status(
                    self.session.manifest_path,
                    self.session.profile_path,
                    self.session.inspection,
                    self._color_source(),
                    self.session.params.mode,
                ),
                "noise_sources": noise_source_status(
                    self.session.manifest_path,
                    self.session.inspection,
                    recipe_catalog_snapshot(self.session.manifest_path),
                ),
                "lens_sources": (
                    lens_sources := lens_source_status(
                        self.session.manifest_path,
                        self.session.inspection,
                        self.session.params.lens_id,
                        recipe_catalog_snapshot(self.session.manifest_path),
                    )
                ),
                "optics_selection": optics_selection(self.session.params, lens_sources),
                "color_sources": color_source_status(
                    self.session.manifest_path,
                    self.session.profile_path,
                    self.session.inspection,
                ),
                "defaults": asdict(type(self.session.params)()),
                "demosaicing_options": describe_options(),
                "effective_demosaicing_options": effective_options(
                    self.session.params.demosaicing, self.session.params.demosaicing_params
                ),
                "parameter_effects": {
                    "compute_device": {"preview": True, "export": True},
                    "compute_device_note": "Machine preference (not stored in recipes). On the GPU: preview, CFA noise reduction and chromatic aberration; bilinear/Malvar demosaicing and color only with float32. The rest is computed on the CPU.",
                    "exposure_ev": {"preview": True, "export": True},
                    "rotate_quarter_turns": {"preview": True, "export": True},
                    **{name: {"preview": True, "export": True} for name in FRAMING_PARAMETERS[1:]},
                    "crop_note": "Fractions of the sensor image, applied before the turns. Shown and exported; preview images and coordinates returned by MCP stay uncropped.",
                    "rotate_note": "Turns what the window shows and the exported files; preview images and coordinates returned by MCP stay in sensor orientation.",
                    "apply_hue_sat_map": {"preview": True, "export": True},
                    "apply_look_table": {"preview": True, "export": True},
                    "apply_tone_curve": {"preview": True, "export": True},
                    "apply_baseline_exposure": {"preview": True, "export": True},
                    **{
                        key: {"preview": True, "export": True}
                        for key in (
                            "lca_enabled",
                            "lca_method",
                            "lca_red_1",
                            "lca_red_3",
                            "lca_red_5",
                            "lca_blue_1",
                            "lca_blue_3",
                            "lca_blue_5",
                        )
                    },
                    **{
                        key: {"preview": True, "export": True}
                        for key in (
                            "lens_enabled",
                            "lens_source",
                            "lens_id",
                            "lens_distortion",
                            "lens_tca",
                            "lens_vignetting",
                            "tca_source",
                            "aberration_apply",
                            "distortion_apply",
                            *MANUAL_PARAMS,
                        )
                    },
                    **{
                        f"sharpen_{key}": {"preview": False, "export": True}
                        for key in ("amount", "method", "radius", "noise_threshold", "halo_limit")
                    },
                    "sharpen_note": "Sharpening only acts in standard mode with sharpen_amount > 0; the fast preview does not show it (see render_sharpness_loupe or HFP).",
                    "note": "apply_tone_curve is the 'profile' tone source; the chart sources are enabled with apply_chart_tone and exclude it.",
                },
                "allowed_domains": {
                    "mode": list(VALID_MODES),
                    "wb_mode": list(VALID_WB_MODES),
                    "color_source": ["auto", "cal", "dcp", "catalog"],
                    "rotate_quarter_turns": [0, 1, 2, 3],
                    "lens_source": ["auto", "cal", "catalog", "manual"],
                    "tca_source": ["lens_source", "auto", "cal", "catalog"],
                    "demosaicing": list(VALID_DEMOSAICING),
                    "sharpen_method": list(SHARPEN_METHODS),
                    "denoise_source": ["AUTO", "MANIFEST", "MANUAL", "EXTERNAL"],
                    "compute_device": list(COMPUTE_DEVICES),
                    "lca_domain": list(VALID_LCA_DOMAINS),
                    "lca_method": ["auto", "manual"],
                    "aberration_source": list(ABERRATION_SOURCES),
                    "distortion_source": list(DISTORTION_SOURCES),
                    "target_dtype": list(VALID_DTYPES),
                    "output_format": list(VALID_OUTPUT_FORMATS),
                    "color_space": list(VALID_COLOR_SPACES),
                    "encoding": list(VALID_ENCODINGS),
                },
            },
        )

    def _checked_crop(self, clean: dict[str, Any]) -> dict[str, Any]:
        """A complete and valid crop from the crop fields of one update."""
        p = self.session.params
        names = ("crop_left", "crop_top", "crop_width", "crop_height")
        given = set(names) & set(clean)
        enabled = clean.get("crop_enabled", True if given else p.crop_enabled)
        if type(enabled) is not bool:
            raise McpParameterError("crop_enabled must be true or false.", parameter="crop_enabled")
        if not enabled and not given:
            return {**clean, "crop_enabled": False, **dict(zip(names, FULL, strict=True))}
        values = {name: float(clean.get(name, getattr(p, name))) for name in names}
        left, top, width, height = values.values()
        if not (
            0.0 <= left < 1.0
            and 0.0 <= top < 1.0
            and 0.0 < width <= 1.0 - left + 1e-9
            and 0.0 < height <= 1.0 - top + 1e-9
        ):
            raise McpParameterError(
                "The crop must be a rectangle of fractions inside the image.",
                parameter="crop_width",
            )
        geometry = getattr(self.session.inspection, "geometry", None)
        if enabled and geometry is not None:
            size = geometry.visible_size
            _, _, w, h = pixel_rect((left, top, width, height), size)
            if w < min(MIN_SIZE, size[0]) or h < min(MIN_SIZE, size[1]):
                raise McpParameterError(
                    f"The crop must be at least {MIN_SIZE} sensor pixels per side.",
                    parameter="crop_width",
                )
        return {**clean, "crop_enabled": enabled, **values}

    def update_parameters(self, *, _validate_only: bool = False, **updates: Any) -> dict[str, Any]:
        """Validate and update DevelopParameters, synchronizing GUI widgets if attached."""
        p = self.session.params
        clean = {k: v for k, v in updates.items() if v is not None}
        if not clean:
            return self.get_parameters()
        device = clean.pop("compute_device", None)
        aberration = clean.pop("aberration_source", None)
        distortion = clean.pop("distortion_source", None)
        self._check_source_choices(aberration, distortion, clean)
        master = clean.pop("optics_apply", None)
        if master is not None:
            clean.setdefault("aberration_apply", master)
            clean.setdefault("distortion_apply", master)
        if device is not None:
            if device not in COMPUTE_DEVICES:
                raise McpParameterError(
                    "Invalid compute_device.", parameter="compute_device", allowed=COMPUTE_DEVICES
                )
            status = device_report()
            if device == "gpu" and not status["gpu_available"]:
                raise McpParameterError(
                    f"GPU not available: {status['gpu_unavailable_reason']}",
                    parameter="compute_device",
                    allowed=("cpu",),
                )

        unknown = set(clean) - set(asdict(p))
        if unknown:
            raise McpParameterError(
                f"Unknown parameters: {sorted(unknown)}",
                stage="parameters",
                parameter=sorted(unknown)[0],
                allowed=sorted(asdict(p)),
            )

        if "mode" in clean and clean["mode"] not in VALID_MODES:
            raise McpParameterError("Invalid mode.", parameter="mode", allowed=VALID_MODES)
        if "color_source" in clean and clean["color_source"] not in (
            "auto",
            "cal",
            "dcp",
            "catalog",
        ):
            raise McpParameterError(
                "Invalid color source.",
                parameter="color_source",
                allowed=("auto", "cal", "dcp", "catalog"),
            )
        if "wb_mode" in clean and clean["wb_mode"] not in VALID_WB_MODES:
            raise McpParameterError("Invalid wb_mode.", parameter="wb_mode", allowed=VALID_WB_MODES)
        if "demosaicing" in clean and clean["demosaicing"] not in VALID_DEMOSAICING:
            raise McpParameterError(
                "Invalid demosaicing algorithm.",
                parameter="demosaicing",
                allowed=VALID_DEMOSAICING,
            )
        if "lca_domain" in clean and clean["lca_domain"] not in VALID_LCA_DOMAINS:
            raise McpParameterError(
                "Invalid LCA domain.", parameter="lca_domain", allowed=VALID_LCA_DOMAINS
            )
        if "target_dtype" in clean and clean["target_dtype"] not in VALID_DTYPES:
            raise McpParameterError(
                "Invalid target_dtype.", parameter="target_dtype", allowed=VALID_DTYPES
            )
        if "output_format" in clean and clean["output_format"] not in VALID_OUTPUT_FORMATS:
            raise McpParameterError(
                "Invalid output_format.", parameter="output_format", allowed=VALID_OUTPUT_FORMATS
            )
        if "color_space" in clean and clean["color_space"] not in VALID_COLOR_SPACES:
            raise McpParameterError(
                "Invalid color_space.", parameter="color_space", allowed=VALID_COLOR_SPACES
            )
        if "encoding" in clean and clean["encoding"] not in VALID_ENCODINGS:
            raise McpParameterError(
                "Invalid encoding.", parameter="encoding", allowed=VALID_ENCODINGS
            )

        new_fmt = clean.get("output_format", p.output_format)
        new_cs = clean.get("color_space", p.color_space)
        if new_fmt == "jpeg":
            if "color_space" not in clean and new_cs == "xyz_d50":
                clean["color_space"] = "srgb"
                new_cs = "srgb"
            elif new_cs == "xyz_d50":
                raise McpParameterError(
                    "JPEG requires an RGB space (not 'xyz_d50').",
                    stage="export",
                    parameter="color_space",
                    allowed=[cs for cs in VALID_COLOR_SPACES if cs != "xyz_d50"],
                )
            clean.setdefault("encoding", "uint8")

        if "jpeg_quality" in clean:
            q = int(clean["jpeg_quality"])
            if not 1 <= q <= 100:
                raise McpParameterError(
                    "jpeg_quality must be between 1 and 100.",
                    parameter="jpeg_quality",
                )
            clean["jpeg_quality"] = q

        if "exposure_ev" in clean:
            ev = float(clean["exposure_ev"])
            if not -4.0 <= ev <= 4.0:
                raise McpParameterError(
                    "exposure_ev must be between -4.0 and 4.0 EV.",
                    parameter="exposure_ev",
                )
            clean["exposure_ev"] = ev

        if "denoise_radius" in clean:
            rad = clean["denoise_radius"]
            if type(rad) is not int or not 0 <= rad <= 18 or rad % 2:
                raise McpParameterError(
                    "denoise_radius must be even and between 0 and 18.", parameter="denoise_radius"
                )
            clean["denoise_radius"] = rad

        if "denoise_strength" in clean:
            st = float(clean["denoise_strength"])
            if not np.isfinite(st) or not 0 <= st <= 1:
                raise McpParameterError(
                    "denoise_strength must be between 0 and 1.",
                    parameter="denoise_strength",
                )
            clean["denoise_strength"] = st

        for key, (low, high) in SHARPEN_LIMITS.items():
            name = f"sharpen_{key}"
            if name in clean:
                value = float(clean[name])
                if not np.isfinite(value) or not low <= value <= high:
                    raise McpParameterError(
                        f"{name} must be between {low} and {high}.", parameter=name
                    )
                clean[name] = value
        if "sharpen_method" in clean and clean["sharpen_method"] not in SHARPEN_METHODS:
            raise McpParameterError("Invalid sharpen_method.", parameter="sharpen_method")

        if "lca_method" in clean and clean["lca_method"] not in ("auto", "manual"):
            raise McpParameterError("Invalid lca_method.", parameter="lca_method")
        for key in (f"lca_{name}_{term}" for name in ("red", "blue") for term in (1, 3, 5)):
            if key in clean:
                value = float(clean[key])
                if not np.isfinite(value) or abs(value) > MANUAL_LIMIT_PX:
                    raise McpParameterError(f"{key} out of range.", parameter=key)
                clean[key] = value
        if "tca_source" in clean and clean["tca_source"] not in (
            "lens_source",
            "auto",
            "cal",
            "catalog",
        ):
            raise McpParameterError("Invalid tca_source.", parameter="tca_source")
        # Asking for a correction over MCP also applies it, unless said otherwise.
        if clean.get("lca_enabled"):
            clean.setdefault("aberration_apply", True)
        if clean.get("lens_enabled"):
            clean.setdefault("aberration_apply", True)
            clean.setdefault("distortion_apply", True)
        if "lens_source" in clean and clean["lens_source"] not in (
            "auto",
            "cal",
            "catalog",
            "manual",
        ):
            raise McpParameterError("Invalid lens_source.", parameter="lens_source")
        for key, (_, low, high, _default) in MANUAL_PARAMS.items():
            if key in clean:
                value = float(clean[key])
                if not np.isfinite(value) or not low <= value <= high:
                    raise McpParameterError(f"{key} out of range.", parameter=key)
                clean[key] = value
        if "denoise_catalog" in clean and type(clean["denoise_catalog"]) is not bool:
            raise McpParameterError("denoise_catalog must be boolean.", parameter="denoise_catalog")
        if "denoise_source" in clean and clean["denoise_source"] not in (
            "AUTO",
            "MANIFEST",
            "MANUAL",
            "EXTERNAL",
        ):
            raise McpParameterError("Invalid denoise_source.", parameter="denoise_source")
        if "denoise_h" in clean:
            value = float(clean["denoise_h"])
            if not np.isfinite(value) or not 0.1 <= value <= 4:
                raise McpParameterError("denoise_h out of range.", parameter="denoise_h")
            clean["denoise_h"] = value
        if "denoise_patch_size" in clean:
            value = clean["denoise_patch_size"]
            if type(value) is not int or not 1 <= value <= 31 or value % 2 != 1:
                raise McpParameterError(
                    "denoise_patch_size must be odd and between 1 and 31.",
                    parameter="denoise_patch_size",
                )
        for key in (
            "denoise_sigma_r",
            "denoise_sigma_g1",
            "denoise_sigma_g2",
            "denoise_sigma_b",
            "denoise_signal_min",
            "denoise_signal_max",
        ):
            if key in clean:
                value = float(clean[key])
                upper = 16.0 if key.startswith("denoise_signal_") else 1.0
                if not np.isfinite(value) or not 0 <= value <= upper:
                    raise McpParameterError(f"{key} out of range.", parameter=key)
                clean[key] = value
        if clean.get("denoise_signal_min", p.denoise_signal_min) >= clean.get(
            "denoise_signal_max", p.denoise_signal_max
        ):
            raise McpParameterError(
                "The signal range must be increasing.", parameter="denoise_signal_min"
            )

        if "rotate_quarter_turns" in clean:
            turns = clean["rotate_quarter_turns"]
            if type(turns) is not int or not 0 <= turns <= 3:
                raise McpParameterError(
                    "rotate_quarter_turns must be 0, 1, 2 or 3.",
                    parameter="rotate_quarter_turns",
                    allowed=(0, 1, 2, 3),
                )

        rect_names = ("crop_left", "crop_top", "crop_width", "crop_height")
        if "crop_enabled" in clean or set(rect_names) & set(clean):
            clean = self._checked_crop(clean)

        algorithm = clean.get("demosaicing", p.demosaicing)
        if "demosaicing_params" in clean or algorithm != p.demosaicing:
            given = clean.get("demosaicing_params") or {}
            try:
                check_options(algorithm, given)
            except ScientificRawError as exc:
                raise McpParameterError(
                    exc.message,
                    parameter="demosaicing_params",
                    allowed=tuple(DEMOSAIC_OPTIONS[algorithm]),
                ) from exc

        if _validate_only:
            return clean

        if "demosaicing_params" in clean or algorithm != p.demosaicing:
            # Options of another method are never carried over; a null removes one.
            kept = p.demosaicing_params if algorithm == p.demosaicing else {}
            merged = {**kept, **(clean.get("demosaicing_params") or {})}
            clean["demosaicing_params"] = {k: v for k, v in merged.items() if v is not None}
        # As the panel: choosing another source applies nothing until that tab is applied.
        if aberration is not None:
            chosen_values = aberration_source_parameters(aberration)
            if any(getattr(p, k) != v for k, v in chosen_values.items()):
                clean.setdefault("aberration_apply", False)
            clean.update(chosen_values)
        if distortion is not None:
            chosen = replace(p, **{k: v for k, v in clean.items() if k == "tca_source"})
            values = distortion_source_parameters(chosen, distortion)
            if any(getattr(p, k) != v for k, v in values.items() if k != "tca_source"):
                clean.setdefault("distortion_apply", False)
            clean.update({k: v for k, v in values.items() if k not in clean or k == "tca_source"})
        if "aberration_apply" in clean or "distortion_apply" in clean:
            clean.setdefault(
                "lens_enabled",
                bool(
                    clean.get("aberration_apply", p.aberration_apply)
                    or clean.get("distortion_apply", p.distortion_apply)
                ),
            )
        # An agent asking for the automatic correction also asks the window to estimate it.
        if aberration == "auto" or clean.get("lca_method") == "auto" or clean.get("lca_enabled"):
            if hasattr(self.session, "lca_estimate_for"):
                self.session.lca_estimate_for = self.session.raw_path

        source_changed = "color_source" in clean and clean["color_source"] != p.color_source
        if (
            source_changed
            and clean["color_source"] in ("dcp", "catalog")
            and clean.get("wb_mode", p.wb_mode) in ("evaluator", "measured")
        ):
            # Those sources have no neutral of their own, and the CAL's one belongs to the CAL.
            clean["wb_mode"] = "camera"
            message = (
                "White balance changed to 'camera': the chosen source has no neutral of its own."
            )
            if self._window() is not None:
                from scientific_raw.gui import (
                    agent_texts,
                )  # GUI session only: headless has no window

                self.session.warning_occurred.emit(agent_texts.white_balance_reset())
            else:
                self._record_log(message)
        if self._window() is None and any(
            key in clean and clean[key] != getattr(p, key)
            for key in ("wb_mode", "exposure_ev", "color_source")
        ):
            self.session.chart_neutral = None
            self.session.chart_tone_nodes = None
            self.session.chart_exposure_gain = None
            self.session.chart_wb_evidence = None
            self.session.chart_tone_evidence = None
        for k, v in clean.items():
            setattr(p, k, v)
        if clean.get("apply_tone_curve") and self._window() is None:
            self.session.chart_tone_nodes = None
            self.session.chart_exposure_gain = None
            self.session.chart_tone_evidence = None
        if set(clean) - set(FRAMING_PARAMETERS):  # framing changes no measured value
            self._invalidate_headless_noise()
        device_changed = device is not None and device != compute_device()
        if device is not None:
            # For this process only: the saved preference of the user is changed from the menu.
            set_preferred_device(device)

        refresh_preview = device_changed or bool(
            {"wb_mode", "exposure_ev", "color_source"} & set(clean)
        )
        selection: dict[str, Any] | None = None
        unavailable: list[str] = []
        if aberration is not None or distortion is not None or _OPTICS_PARAMS & set(clean):
            selection = optics_selection(
                p,
                lens_source_status(
                    self.session.manifest_path,
                    self.session.inspection,
                    p.lens_id,
                    recipe_catalog_snapshot(self.session.manifest_path),
                ),
            )
            for tab, wanted in (("aberration", aberration), ("distortion", distortion)):
                if wanted is not None and selection[tab] == "off":
                    set_optics_apply(p, tab, False)
            if aberration is not None or distortion is not None:
                selection["applied"] = (
                    selection["aberration_applied"] or selection["distortion_applied"]
                )
            unavailable = [
                f"SOURCE_NOT_AVAILABLE:{name}_source={wanted}"
                for name, wanted in (("aberration", aberration), ("distortion", distortion))
                if wanted is not None and selection[name] != wanted
            ]
        changed = sorted([*clean, *(["compute_device"] if device is not None else [])])
        self._notify_ui("params_updated", {"changed": changed, "refresh_preview": refresh_preview})

        validation_task = None
        if source_changed or (
            "mode" in clean and (self.session.calibration is not None or self._has_color_inputs())
        ):
            win = self._window()
            if win is not None:
                validation_task = win.input_section._revalidate_calibration()
            else:
                self._revalidate_calibration()

        if self._window() is None and refresh_preview and self.session.raw_path is not None:
            self.render_preview()

        self._record_log(f"Parameters updated: {changed}")
        return self._envelope(
            action="update_parameters",
            stage="parameters",
            summary=f"Updated {len(changed)} parameters ({', '.join(changed)}).",
            data={
                "updated": changed,
                "parameters": asdict(p),
                "compute": device_report(),
                "validation_task_id": validation_task,
                **({"optics_selection": selection} if selection is not None else {}),
            },
            warnings=unavailable,
        )

    def _check_source_choices(
        self, aberration: str | None, distortion: str | None, clean: dict[str, Any]
    ) -> None:
        """The source arguments replace the low level ones; both at once would be ambiguous."""
        for name, value, allowed, replaced in (
            (
                "aberration_source",
                aberration,
                ABERRATION_SOURCES,
                ("lca_enabled", "lca_method", "lens_tca", "tca_source"),
            ),
            ("distortion_source", distortion, DISTORTION_SOURCES, ("lens_source",)),
        ):
            if value is None:
                continue
            if value not in allowed:
                raise McpParameterError(f"Invalid {name}.", parameter=name, allowed=allowed)
            clash = sorted(set(replaced) & set(clean))
            if clash:
                raise McpParameterError(
                    f"Give {name} or {', '.join(clash)}, not both.", parameter=name
                )
