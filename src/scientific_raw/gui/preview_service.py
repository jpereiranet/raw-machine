"""Fast non-quantitative preview pipeline (ARCH-002) with proper white balance."""

from __future__ import annotations

import json
import os
import threading
import weakref
from pathlib import Path
from typing import Any, Literal

import numpy as np
from numpy.typing import NDArray

from scientific_raw.color import (
    apply_profile_hue_sat_map,
    apply_working_trc,
    compute_camera_to_xyz_d50_matrix,
    evaluate_camera_rgb_to_xyz_d50,
    resolve_hue_sat_table,
    without_hue_sat_map,
    xyz_d50_to_working_matrix,
    xyz_d50_to_working_rgb,
)
from scientific_raw.color.rendering import (
    active_layers,
    apply_rendering_layers,
    camera_baseline_exposure,
)
from scientific_raw.core.buffers import ImageBuffer, RawFrame
from scientific_raw.core.crop import pixel_rect
from scientific_raw.core.errors import ErrorCode, ScientificRawError
from scientific_raw.core.metadata import ProcessingContext
from scientific_raw.decoders import RawInspectionReport, RawPyDecoder
from scientific_raw.execution.backend import PROCESSING_BACKENDS, load_cupy
from scientific_raw.execution.parallel import run_tiles
from scientific_raw.gui.preview_gpu import render_display
from scientific_raw.i18n import tr_ui
from scientific_raw.measurement.tone_curve import (
    apply_proportional_tail_curve,
    build_tone_candidate,
)
from scientific_raw.optics.cal_lens import lens_block_of_file
from scientific_raw.optics.lca_engine import Geometry as LcaGeometry
from scientific_raw.optics.lca_engine import Profile as LcaProfile
from scientific_raw.optics.lca_manual import (
    MANUAL_LIMIT_PX,
    cfa_string,
    coefficients_from_maps,
    resolve_lca_options,
    terms_of_profile,
)
from scientific_raw.optics.lens_catalog import resolve_lens_plan, resolve_lens_request
from scientific_raw.optics.lens_manual import parameter_values
from scientific_raw.optics.lens_operator import correct_lens
from scientific_raw.provenance.develop_recipe import recipe_catalog_snapshot
from scientific_raw.radiometry import (
    LinearizeTableOperator,
    NormalizePerPlaneOperator,
    SubtractBlackOperator,
)
from scientific_raw.reconstruction.demosaicing import resolve_bayer_pattern
from scientific_raw.reconstruction.demosaicing.algorithms.superpixel import demosaic_superpixel
from scientific_raw.workflows.inputs import (
    _resolve_profile_inputs,
    _resolve_wb_neutral,
    require_capture,
)

_CTX = "PreviewService"


class PreviewResult:
    """Display-ready preview image and linear statistics for the histogram."""

    def __init__(
        self,
        display_rgb_u8: NDArray[np.uint8],
        linear_rgb: NDArray[np.float32],
        below_zero_fraction: float,
        above_one_fraction: float,
        wb_applied: bool,
        calibrated_rgb: bool = False,
        xyz_d50: NDArray[np.float32] | None = None,
        lca_diagnostics: dict[str, Any] | None = None,
        lens_diagnostics: dict[str, Any] | None = None,
        backend: str = "cpu",
    ) -> None:
        self.display_rgb_u8 = display_rgb_u8
        self.linear_rgb = linear_rgb
        self.below_zero_fraction = below_zero_fraction
        self.above_one_fraction = above_one_fraction
        self.wb_applied = wb_applied
        self.calibrated_rgb = calibrated_rgb
        self.xyz_d50 = xyz_d50
        self.lca_diagnostics = lca_diagnostics
        self.lens_diagnostics = lens_diagnostics
        self.backend = backend
        self.storage = "memory"


_MAPPED_WRITE_BYTES = 8 * 1024 * 1024
_MAPPED_WRITE_ROWS = 64


def _write_npy(path: Path, array: np.ndarray) -> None:
    """Write one preview array; large ones are copied into the file by several threads.

    Only on Windows: NTFS reserves the whole file when it is mapped, so a full disk is
    reported as an OSError. A sparse file elsewhere could fail while pages are written.
    """
    if os.name != "nt" or array.nbytes < _MAPPED_WRITE_BYTES:
        np.save(path, array, allow_pickle=False)
        return
    target = np.lib.format.open_memmap(path, mode="w+", dtype=array.dtype, shape=array.shape)
    try:

        def _copy(y0: int) -> None:
            target[y0 : y0 + _MAPPED_WRITE_ROWS] = array[y0 : y0 + _MAPPED_WRITE_ROWS]

        run_tiles(_copy, range(0, array.shape[0], _MAPPED_WRITE_ROWS))
    finally:
        target._mmap.close()


def store_preview_on_disk(result: PreviewResult, scratch: Any) -> PreviewResult:
    """Map preview arrays until their last consumer releases each array or view."""
    lease = scratch.lease(kind="preview")
    directory = lease.__enter__()
    arrays = [("display_rgb_u8", result.display_rgb_u8), ("linear_rgb", result.linear_rgb)]
    if result.xyz_d50 is not None:
        arrays.append(("xyz_d50", result.xyz_d50))
    mapped: list[tuple[str, np.memmap]] = []
    try:
        for name, array in arrays:
            path = directory / f"{name}.npy"
            _write_npy(path, array)
            mapping = np.load(path, mmap_mode="r", allow_pickle=False)
            if not isinstance(mapping, np.memmap):
                raise TypeError(
                    tr_ui(_CTX, "preview.err_memmap", "Temporary preview is not a memory map")
                )
            mapped.append((name, mapping))
    except BaseException:
        for _, mapping in mapped:
            mapping._mmap.close()
        lease.__exit__(None, None, None)
        raise

    lock = threading.Lock()
    remaining = len(mapped)

    def release(mapping_handle: Any) -> None:
        nonlocal remaining
        with lock:
            mapping_handle.close()
            remaining -= 1
            if remaining == 0:
                lease.__exit__(None, None, None)

    for name, mapping in mapped:
        weakref.finalize(mapping, release, mapping._mmap)
        setattr(result, name, mapping)
    result.storage = "scratch_memmap"
    return result


def kept_statistics(
    result: PreviewResult, crop: tuple[float, float, float, float] | None
) -> tuple[Any, Any, float, float]:
    """Linear RGB, XYZ and clipping fractions of the part of a preview that is kept."""
    linear, xyz = result.linear_rgb, result.xyz_d50
    if crop is None:
        return linear, xyz, result.below_zero_fraction, result.above_one_fraction
    x0, y0, w, h = pixel_rect(crop, (linear.shape[1], linear.shape[0]))
    linear = linear[y0 : y0 + h, x0 : x0 + w]
    if xyz is not None:
        xyz = xyz[y0 : y0 + h, x0 : x0 + w]
    total = int(linear.size) or 1
    below = float(np.count_nonzero(linear < 0.0) / total)
    above = float(np.count_nonzero(linear > 1.0) / total)
    return linear, xyz, below, above


def render_stored_preview(service: Any, scratch: Any, *args: Any, **kwargs: Any) -> PreviewResult:
    """Render without changing scientific inputs, then move result arrays to scratch."""
    with scratch.lease():
        return store_preview_on_disk(service.render_fast_preview(*args, **kwargs), scratch)


def manual_terms_of(diagnostics: dict[str, Any]) -> dict[str, float] | None:
    """The estimated profile as manual coefficients; ``None`` if there is none to copy."""
    if not diagnostics.get("applied") or not diagnostics.get("profile"):
        return None
    red, blue = terms_of_profile(diagnostics["profile"])
    values = {
        f"lca_{name}_{term}": round(value, 4)
        for name, row in (("red", red), ("blue", blue))
        for term, value in zip((1, 3, 5), row, strict=True)
    }
    return values if all(abs(value) <= MANUAL_LIMIT_PX for value in values.values()) else None


def estimate_lca(raw_path: Path, device: str = "cpu") -> dict[str, Any]:
    """Automatic LCA estimate as manual coefficients; ``coefficients`` is ``None`` if not valid."""
    from scientific_raw.optics.lca_adapter import analyze_lca

    service = PreviewService()
    frame, _, pattern = service._load_frame(raw_path)
    _, result = analyze_lca(
        service.normalized_cfa(frame, pattern, require_levels=True), pattern, device=device
    )
    diagnostics: dict[str, Any] = result.to_dict()  # type: ignore[no-untyped-call]
    return {
        "status": result.status,
        "coefficients": manual_terms_of(diagnostics),
        "diagnostics": diagnostics,
    }


def analyze_manual_lca(
    raw_path: Path, options: dict[str, Any], device: str = "cpu"
) -> dict[str, Any]:
    """Edges of the captured CFA before and after the manual correction ``options``."""
    from scientific_raw.optics.lca_adapter import analyze_lca

    service = PreviewService()
    frame, _, pattern = service._load_frame(raw_path)
    buf = service.normalized_cfa(frame, pattern, require_levels=True)
    height, width = buf.data.shape
    resolved = resolve_lca_options(options, (width, height), pattern)
    _, result = analyze_lca(
        buf,
        pattern,
        mode="manual",
        profile=LcaProfile.from_dict(resolved["profile"]),  # type: ignore[no-untyped-call]
        device=device,
    )
    diagnostics: dict[str, Any] = result.to_dict()  # type: ignore[no-untyped-call]
    return diagnostics


def copy_lens_terms(
    raw_path: Path, manifest_path: Path | None, lens_id: str, snapshot: dict[str, Any] | None = None
) -> dict[str, Any]:
    """Manual parameters reproducing the measured (``lens_id="cal"``) or a database lens."""
    from optics_core import manual_terms

    frame, _, _ = PreviewService()._load_frame(raw_path)
    manifest = {"lens_calibration": lens_block_of_file(manifest_path)} if lens_id == "cal" else None
    plan, _ = resolve_lens_plan(
        frame,
        lens_id=lens_id,
        components=("distortion", "vignetting"),
        snapshot=snapshot,
        manifest=manifest,
    )
    width, height = frame.buffer.descriptor.geometry.visible_size
    terms, notes = manual_terms(plan, width, height)
    return {"parameters": parameter_values(terms), "notes": notes}


def copy_lca_terms(
    raw_path: Path, manifest_path: Path | None, lens_id: str, snapshot: dict[str, Any] | None = None
) -> dict[str, Any]:
    """Manual LCA coefficients following the measured (``lens_id="cal"``) or a database lens."""
    from optics_core import build

    frame, _, pattern = PreviewService()._load_frame(raw_path)
    manifest = {"lens_calibration": lens_block_of_file(manifest_path)} if lens_id == "cal" else None
    plan, _ = resolve_lens_plan(
        frame, lens_id=lens_id, components=("chromatic",), snapshot=snapshot, manifest=manifest
    )
    width, height = frame.buffer.descriptor.geometry.visible_size
    correction = build(plan, width, height)
    geometry = LcaGeometry(height, width, cfa_string(pattern))
    return {
        "coefficients": coefficients_from_maps(correction.tca_red, correction.tca_blue, geometry)
    }


class PreviewService:
    """Caches decoded RawFrame and computes white-balanced fast sRGB display previews."""

    def __init__(self) -> None:
        self._cached_path: Path | None = None
        self._cached_frame: RawFrame | None = None
        self._cached_insp: RawInspectionReport | None = None
        self._cached_pattern: tuple[tuple[str, str], tuple[str, str]] | None = None
        # "original" or "manual" or "auto" -> (frame, request key, camera RGB, LCA diagnostics).
        # One slot each, so that switching the corrections on and off does not analyse again.
        self._rgb_slots: dict[str, tuple[RawFrame, str, np.ndarray, dict[str, Any] | None]] = {}
        # (RAW path, manual request) -> diagnostics measured on request
        self._lca_analyses: dict[tuple[Path | None, str], dict[str, Any]] = {}
        self._gpu_camera_rgb: tuple[np.ndarray, Any] | None = None  # (host, device)
        # (camera RGB, options key, corrected camera RGB, lens diagnostics)
        self._cached_lens_rgb: tuple[np.ndarray, str, np.ndarray, dict] | None = None

    def invalidate(self) -> None:
        """Clear cached decoded frame."""
        self._cached_path = None
        self._cached_frame = None
        self._cached_insp = None
        self._cached_pattern = None
        self._rgb_slots = {}
        self._lca_analyses = {}
        self._gpu_camera_rgb = None
        self._cached_lens_rgb = None

    def drop_lens_data(self) -> None:
        """Forget the corrected image so the lens profile is read again."""
        self._cached_lens_rgb = None

    @staticmethod
    def _check_chart_gain(gain: float, exposure_ev: float) -> None:
        if exposure_ev != 0:
            raise ValueError(
                tr_ui(
                    _CTX,
                    "preview.err_gain_plus_ev",
                    "Chart tonal gain cannot be combined with preview exposure",
                )
            )
        if not np.isfinite(gain) or gain <= 0.0:
            raise ValueError(
                tr_ui(_CTX, "preview.err_gain_positive", "Tonal gain must be finite and positive")
            )

    def _render_gpu(
        self,
        xp: Any,
        cam_rgb: np.ndarray,
        lca_diagnostics: dict | None,
        *,
        wb_applied: bool,
        calibrated_rgb: bool,
        **maths: Any,
    ) -> PreviewResult:
        cached = self._gpu_camera_rgb
        if cached is None or cached[0] is not cam_rgb:
            cached = self._gpu_camera_rgb = (cam_rgb, xp.asarray(cam_rgb))
        return PreviewResult(
            **render_display(xp, cached[1], **maths),
            wb_applied=wb_applied,
            calibrated_rgb=calibrated_rgb,
            lca_diagnostics=lca_diagnostics,
            backend="gpu",
        )

    def remember_lca_analysis(
        self, raw_path: Path, options: dict[str, Any], diagnostics: dict[str, Any]
    ) -> None:
        """Keep the analysis of a manual request; previews with the same numbers report it."""
        self._lca_analyses[(raw_path, json.dumps(options, sort_keys=True))] = diagnostics

    def _camera_rgb(
        self,
        frame: RawFrame,
        pattern: tuple[tuple[str, str], tuple[str, str]],
        lca_enabled: bool,
        lca_options: dict[str, Any] | None = None,
        device: str = "cpu",
        lca_apply: bool = True,
        raw_path: Path | None = None,
    ) -> tuple[np.ndarray, dict[str, Any] | None]:
        """Superpixel camera RGB, which no WB, profile or tone control changes.

        ``lca_enabled`` asks for the aberration to be reported; ``lca_apply`` for it to be in
        the image. ``in_image`` in the diagnostics says which happened.
        """
        if lca_enabled and not lca_options:
            return self._auto_lca_rgb(frame, pattern, device, lca_apply)
        request = lca_options if lca_enabled and lca_apply else None
        kind = "manual" if request else "original"
        key = json.dumps(request, sort_keys=True)
        cached = self._slot(kind, frame, key)
        if cached is None:
            buf = self.normalized_cfa(frame, pattern, require_levels=request is not None)
            data, report = buf.data, None
            if request:
                from scientific_raw.optics.lca_manual import corrected_mosaic

                valid = np.isfinite(buf.data)
                for mask in (
                    (buf.masks.invalid, buf.masks.saturated, buf.masks.near_saturated)
                    if buf.masks
                    else ()
                ):
                    if mask is not None:
                        valid &= ~mask
                data, _, report = corrected_mosaic(buf.data, pattern, valid, request, device)
            cached = self._keep(kind, frame, key, self._superpixel(data, pattern), report)
        cam_rgb, report = cached
        if not lca_enabled:
            return cam_rgb, None
        measured = self._lca_analyses.get((raw_path, json.dumps(lca_options, sort_keys=True)))
        report = measured or report or {"status": "NOT_ANALYZED", "applied": False}
        return cam_rgb, {**report, "in_image": lca_apply and bool(report["applied"])}

    def _auto_lca_rgb(
        self,
        frame: RawFrame,
        pattern: tuple[tuple[str, str], tuple[str, str]],
        device: str,
        lca_apply: bool,
    ) -> tuple[np.ndarray, dict[str, Any]]:
        cached = self._slot("auto", frame, "")
        if cached is None:
            from scientific_raw.optics.lca_adapter import analyze_lca

            try:
                buf, result = analyze_lca(
                    self.normalized_cfa(frame, pattern, require_levels=True), pattern, device=device
                )
            except (ScientificRawError, ValueError) as exc:
                if lca_apply:
                    raise
                # Only the report was wanted: the image can still be shown.
                cam_rgb, _ = self._camera_rgb(frame, pattern, False)
                failed = {"status": "ANALYSIS_ERROR", "applied": False, "error": str(exc)}
                return cam_rgb, {**failed, "in_image": False}
            cached = self._keep(
                "auto",
                frame,
                "",
                self._superpixel(buf.data, pattern),
                result.to_dict(),  # type: ignore[no-untyped-call]
            )
        cam_rgb, report = cached
        assert report is not None
        if not lca_apply:
            cam_rgb, _ = self._camera_rgb(frame, pattern, False)
        return cam_rgb, {**report, "in_image": lca_apply and bool(report["applied"])}

    def _slot(
        self, kind: str, frame: RawFrame, key: str
    ) -> tuple[np.ndarray, dict[str, Any] | None] | None:
        cached = self._rgb_slots.get(kind)
        if cached is None or cached[0] is not frame or cached[1] != key:
            return None
        return cached[2], cached[3]

    def _keep(
        self,
        kind: str,
        frame: RawFrame,
        key: str,
        cam_rgb: np.ndarray,
        report: dict[str, Any] | None,
    ) -> tuple[np.ndarray, dict[str, Any] | None]:
        if any(slot[0] is not frame for slot in self._rgb_slots.values()):
            self._rgb_slots = {}
        self._rgb_slots[kind] = (frame, key, cam_rgb, report)
        return cam_rgb, report

    @staticmethod
    def _superpixel(
        data: np.ndarray, pattern: tuple[tuple[str, str], tuple[str, str]]
    ) -> np.ndarray:
        """Fast 2x2 superpixel demosaic in float32."""
        cam_rgb, _ = demosaic_superpixel(data, pattern, dtype="float32")
        cam_rgb.setflags(write=False)
        return cam_rgb

    def _lens_rgb(
        self,
        frame: RawFrame,
        cam_rgb: np.ndarray,
        options: dict,
        lca_diagnostics: dict | None,
        snapshot: dict | None = None,
        manifest_path: Path | None = None,
        draft: bool = False,
        device: str = "cpu",
    ) -> tuple[np.ndarray, dict | None]:
        """Camera RGB after the catalogue or CAL lens correction; a failure is reported, not hidden."""
        block = lens_block_of_file(manifest_path)
        key = json.dumps(
            [options, ((snapshot or {}).get("lens") or {}).get("downloaded_at"), block, draft],
            sort_keys=True,
        )
        cached = self._cached_lens_rgb
        if cached is not None and cached[0] is cam_rgb and cached[1] == key:
            return cached[2], cached[3]
        try:
            resolved = resolve_lens_request(frame, options, snapshot, {"lens_calibration": block})
            if resolved is None:
                return cam_rgb, None
            plan, status = resolved
            if "chromatic" in plan["components"] and (lca_diagnostics or {}).get("in_image"):
                raise ScientificRawError(
                    ErrorCode.DUPLICATE_CORRECTION,
                    "Lateral chromatic aberration was already corrected",
                )
            if draft:  # half resolution and bilinear while a control is being dragged
                height, width = cam_rgb.shape[:2]
                corrected, _, _, _ = correct_lens(cam_rgb[::2, ::2], plan, order=1, device=device)
                corrected = corrected.repeat(2, axis=0).repeat(2, axis=1)[:height, :width]
            else:
                corrected, _, _, _ = correct_lens(cam_rgb, plan, device=device)
        except ScientificRawError as exc:
            if exc.code == ErrorCode.CANCELLED:
                raise
            return cam_rgb, {"error": str(exc)}
        corrected = corrected.astype(np.float32, copy=False)
        corrected.setflags(write=False)
        self._cached_lens_rgb = (cam_rgb, key, corrected, status)
        return corrected, status

    def _load_frame(
        self,
        raw_path: Path,
    ) -> tuple[RawFrame, RawInspectionReport, tuple[tuple[str, str], tuple[str, str]]]:
        if self._cached_path == raw_path and self._cached_frame is not None:
            assert self._cached_insp is not None
            assert self._cached_pattern is not None
            return self._cached_frame, self._cached_insp, self._cached_pattern

        decoder = RawPyDecoder()
        insp = decoder.inspect(raw_path)
        pattern = insp.cfa_pattern_visible
        if pattern is None:
            raise ScientificRawError(
                ErrorCode.UNSUPPORTED_INPUT, f"Preview needs a Bayer RAW, not {insp.layout.value}"
            )
        frame = decoder.decode(raw_path, report=insp)
        self._cached_path = raw_path
        self._cached_frame = frame
        self._cached_insp = insp
        self._cached_pattern = resolve_bayer_pattern(pattern)
        return frame, insp, self._cached_pattern

    @staticmethod
    def normalized_cfa(
        frame: RawFrame, pattern: tuple, *, dtype: str = "float32", require_levels: bool = False
    ) -> ImageBuffer:
        """Prepare the visible CFA with the same radiometric operations as preview."""
        if require_levels and (
            frame.sensor.black_level_per_plane is None or frame.sensor.white_level_per_plane is None
        ):
            raise ValueError(
                tr_ui(
                    _CTX,
                    "preview.err_lca_levels",
                    "LCA requires explicit black and white levels for each plane",
                )
            )
        black = frame.sensor.black_level_per_plane or {k: 0.0 for k in ("R", "G1", "G2", "B")}
        white = frame.sensor.white_level_per_plane or {k: 65535.0 for k in ("R", "G1", "G2", "B")}
        ctx = ProcessingContext(mode="standard", reference_dtype=dtype)
        buf = LinearizeTableOperator().execute(frame.buffer, {"already_linear": True}, ctx).buffer
        buf = (
            SubtractBlackOperator()
            .execute(
                buf,
                {
                    "visible_pattern": pattern,
                    "black_per_plane": black,
                    "white_per_plane": white,
                    "target_dtype": dtype,
                },
                ctx,
            )
            .buffer
        )
        return (
            NormalizePerPlaneOperator()
            .execute(
                buf,
                {
                    "visible_pattern": pattern,
                    "white_per_plane": white,
                    "b_max_per_plane": {k: float(v) for k, v in black.items()},
                    "target_dtype": dtype,
                },
                ctx,
            )
            .buffer
        )

    def render_fast_preview(
        self,
        raw_path: Path,
        *,
        manifest_path: Path | None = None,
        profile_path: Path | None = None,
        color_source: str = "auto",
        recipe_authorization: Any | None = None,
        wb_mode: Literal["evaluator", "measured", "camera"] = "camera",
        camera_neutral_override: tuple[float, float, float] | None = None,
        chart_tone_nodes: tuple[tuple[float, ...], tuple[float, ...]] | None = None,
        chart_exposure_gain: float | None = None,
        exposure_ev: float = 0.0,
        lca_enabled: bool = False,
        lca_options: dict[str, Any] | None = None,
        lca_apply: bool = True,
        lens_draft: bool = False,
        backend: Literal["cpu", "gpu"] = "cpu",
        apply_hue_sat_map: bool = True,
        apply_look_table: bool = False,
        apply_tone_curve: bool = False,
        apply_baseline_exposure: bool = False,
        lens_options: dict[str, Any] | None = None,
    ) -> PreviewResult:
        """Run a fast float32 superpixel preview with WB/profile for GUI display (ARCH-002)."""
        if backend not in PROCESSING_BACKENDS:
            raise ValueError(f"Unsupported preview backend {backend!r}")
        # The chart tone curve has no GPU implementation; the result states the backend used.
        use_gpu = backend == "gpu" and chart_tone_nodes is None
        xp = load_cupy() if use_gpu else None
        frame, insp, pattern = self._load_frame(raw_path)
        cam_rgb, lca_diagnostics = self._camera_rgb(
            frame, pattern, lca_enabled, lca_options, backend, lca_apply, raw_path
        )
        lens_diagnostics = None
        if lens_options is not None:
            cam_rgb, lens_diagnostics = self._lens_rgb(
                frame,
                cam_rgb,
                lens_options,
                lca_diagnostics,
                recipe_catalog_snapshot(manifest_path),
                manifest_path,
                draft=lens_draft,
                device=backend,
            )
        wb_applied = False
        calibrated_rgb = False
        xyz_d50: NDArray[np.float32] | None = None

        if manifest_path is not None or profile_path is not None or color_source == "catalog":
            manifest, _, profile, _ = _resolve_profile_inputs(
                manifest_path,
                profile_path,
                sensor=frame.sensor,
                mode="standard",
                color_source=color_source,
            )
            if recipe_authorization is not None:
                from scientific_raw.workflows.inputs import resolve_authorized_recipe_inputs

                if manifest_path is None or frame.source_sha256 is None:
                    raise ValueError(
                        tr_ui(
                            _CTX,
                            "preview.err_auth_missing",
                            "Authorization requires identified recipe and RAW",
                        )
                    )
                checked = resolve_authorized_recipe_inputs(
                    manifest_path,
                    frame.source_sha256,
                    recipe_authorization,
                    sensor=frame.sensor,
                    mode="standard",
                )
                if checked[1] != recipe_authorization.manifest_sha256:
                    raise ValueError(
                        tr_ui(_CTX, "preview.err_recipe_cal_changed", "Recipe CAL has changed")
                    )
            else:
                require_capture(manifest_path, manifest, frame.source_sha256)
            if profile is not None:
                look_on, tone_on = active_layers(profile, apply_look_table, apply_tone_curve)
                if apply_baseline_exposure:
                    camera_ev, _ = camera_baseline_exposure(
                        raw_path,
                        frame.sensor.camera_make,
                        frame.sensor.camera_model,
                        recipe_catalog_snapshot(manifest_path),
                    )
                    exposure_ev += camera_ev + profile.baseline_exposure_offset_ev
                if look_on or tone_on:
                    use_gpu, xp = False, None  # these layers have no GPU path
                if not apply_hue_sat_map:
                    profile = without_hue_sat_map(profile)
                neutral = (
                    camera_neutral_override
                    if camera_neutral_override is not None
                    else _resolve_wb_neutral(
                        wb_mode,
                        manifest=manifest,
                        profile=profile,
                        camera_whitebalance=insp.camera_whitebalance,
                    )
                )
                mat = compute_camera_to_xyz_d50_matrix(
                    profile,
                    camera_neutral=neutral,
                    mode="colorimetric",
                )
                if use_gpu:
                    if chart_exposure_gain is not None:
                        self._check_chart_gain(float(chart_exposure_gain), exposure_ev)
                    result = self._render_gpu(
                        xp,
                        cam_rgb,
                        lca_diagnostics,
                        camera_to_xyz=mat,
                        xyz_to_rgb=xyz_d50_to_working_matrix("srgb"),
                        hue_sat=resolve_hue_sat_table(profile, camera_neutral=neutral),
                        xyz_gain=chart_exposure_gain,
                        ev_scale=2.0**exposure_ev,
                        wb_applied=True,
                        calibrated_rgb=True,
                    )
                    result.lens_diagnostics = lens_diagnostics
                    return result
                xyz = evaluate_camera_rgb_to_xyz_d50(
                    cam_rgb,
                    mat,
                    dtype="float32",
                )
                xyz = apply_profile_hue_sat_map(xyz, profile, camera_neutral=neutral)
                if chart_tone_nodes is not None and chart_exposure_gain is not None:
                    raise ValueError(
                        tr_ui(
                            _CTX,
                            "preview.err_tone_plus_gain",
                            "Cannot combine chart tone curve with chart scalar gain",
                        )
                    )
                if chart_tone_nodes is not None:
                    if exposure_ev != 0:
                        raise ValueError(
                            tr_ui(
                                _CTX,
                                "preview.err_tone_plus_ev",
                                "Chart curve cannot be combined with preview exposure",
                            )
                        )
                    curve = build_tone_candidate(*chart_tone_nodes)
                    xyz = apply_proportional_tail_curve(curve, xyz).astype(np.float32)
                elif chart_exposure_gain is not None:
                    gain = float(chart_exposure_gain)
                    self._check_chart_gain(gain, exposure_ev)
                    xyz = (xyz.astype(np.float64) * gain).astype(np.float32)
                if look_on or tone_on:
                    # DNG order: exposure comes before the profile's own layers.
                    xyz = (xyz * np.float32(2.0**exposure_ev)).astype(np.float32)
                    exposure_ev = 0.0
                    xyz = apply_rendering_layers(xyz, profile, look_on, tone_on)
                xyz_d50 = xyz
                rgb = xyz_d50_to_working_rgb(
                    xyz_d50,
                    color_space="srgb",
                    apply_srgb_trc=False,
                    dtype="float32",
                )
                wb_applied = True
                calibrated_rgb = True
            else:
                rgb = cam_rgb
        else:
            rgb = cam_rgb

        if (
            camera_neutral_override is not None
            or chart_tone_nodes is not None
            or chart_exposure_gain is not None
        ) and not wb_applied:
            raise ValueError(
                tr_ui(
                    _CTX,
                    "preview.err_chart_requires_profile",
                    "Chart adjustment requires a camera profile",
                )
            )

        wb_gains = None
        if (
            not wb_applied
            and insp.camera_whitebalance is not None
            and len(insp.camera_whitebalance) >= 3
        ):
            r_g, g_g, b_g = (float(v) for v in insp.camera_whitebalance[:3])
            if r_g > 0.0 and g_g > 0.0 and b_g > 0.0:
                wb_gains = np.array([r_g / g_g, 1.0, b_g / g_g], dtype=np.float32)
                wb_applied = True
        if use_gpu:
            result = self._render_gpu(
                xp,
                cam_rgb,
                lca_diagnostics,
                wb_gains=wb_gains,
                ev_scale=2.0**exposure_ev,
                wb_applied=wb_applied,
                calibrated_rgb=calibrated_rgb,
            )
            result.lens_diagnostics = lens_diagnostics
            return result
        if wb_gains is not None:
            rgb = rgb * wb_gains[None, None, :]

        if exposure_ev != 0.0:
            ev_scale = np.float32(2.0**exposure_ev)
            rgb = rgb * ev_scale
            if xyz_d50 is not None:
                xyz_d50 = xyz_d50 * ev_scale

        if rgb is cam_rgb:
            rgb = cam_rgb.copy()  # the caller owns the result; the cache stays private

        total = int(rgb.size) if rgb.size else 1
        below_zero = float(np.count_nonzero(rgb < 0.0) / total)
        above_one = float(np.count_nonzero(rgb > 1.0) / total)

        srgb = apply_working_trc(np.clip(rgb, 0.0, 1.0), "srgb")
        u8 = np.clip(np.rint(srgb * 255.0), 0.0, 255.0).astype(np.uint8)
        return PreviewResult(
            display_rgb_u8=u8,
            linear_rgb=rgb.astype(np.float32, copy=False),
            below_zero_fraction=below_zero,
            above_one_fraction=above_one,
            wb_applied=wb_applied,
            calibrated_rgb=calibrated_rgb,
            xyz_d50=xyz_d50.astype(np.float32, copy=False) if xyz_d50 is not None else None,
            lca_diagnostics=lca_diagnostics,
            lens_diagnostics=lens_diagnostics,
        )
