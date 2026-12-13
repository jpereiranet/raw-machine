"""Fast non-quantitative preview pipeline (ARCH-002) with proper white balance."""

from __future__ import annotations

import threading
import weakref
from pathlib import Path
from typing import Any, Literal

import numpy as np
from numpy.typing import NDArray

from scientific_raw.color import (
    apply_working_trc,
    compute_camera_to_xyz_d50_matrix,
    evaluate_camera_rgb_to_xyz_d50,
    xyz_d50_to_working_rgb,
)
from scientific_raw.core.buffers import ImageBuffer, RawFrame
from scientific_raw.core.metadata import ProcessingContext
from scientific_raw.decoders import RawInspectionReport, RawPyDecoder
from scientific_raw.decoders.cfa import classify_bayer_pattern
from scientific_raw.i18n import tr_ui
from scientific_raw.measurement.tone_curve import (
    apply_proportional_tail_curve,
    build_tone_candidate,
)
from scientific_raw.radiometry import (
    LinearizeTableOperator,
    NormalizePerPlaneOperator,
    SubtractBlackOperator,
)
from scientific_raw.reconstruction.demosaicing import resolve_bayer_pattern
from scientific_raw.reconstruction.demosaicing.algorithms.superpixel import demosaic_superpixel
from scientific_raw.workflows.pipeline import (
    _resolve_profile_inputs,
    _resolve_wb_neutral,
    require_manifest_capture,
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
    ) -> None:
        self.display_rgb_u8 = display_rgb_u8
        self.linear_rgb = linear_rgb
        self.below_zero_fraction = below_zero_fraction
        self.above_one_fraction = above_one_fraction
        self.wb_applied = wb_applied
        self.calibrated_rgb = calibrated_rgb
        self.xyz_d50 = xyz_d50
        self.lca_diagnostics = lca_diagnostics
        self.storage = "memory"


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
            np.save(path, array, allow_pickle=False)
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


def render_stored_preview(service: Any, scratch: Any, *args: Any, **kwargs: Any) -> PreviewResult:
    """Render without changing scientific inputs, then move result arrays to scratch."""
    with scratch.lease():
        return store_preview_on_disk(service.render_fast_preview(*args, **kwargs), scratch)


class PreviewService:
    """Caches decoded RawFrame and computes white-balanced fast sRGB display previews."""

    def __init__(self) -> None:
        self._cached_path: Path | None = None
        self._cached_frame: RawFrame | None = None
        self._cached_insp: RawInspectionReport | None = None
        self._cached_pattern: tuple[tuple[str, str], tuple[str, str]] | None = None

    def invalidate(self) -> None:
        """Clear cached decoded frame."""
        self._cached_path = None
        self._cached_frame = None
        self._cached_insp = None
        self._cached_pattern = None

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
        frame = decoder.decode(raw_path)
        pattern = (
            insp.cfa_pattern_visible
            if insp.cfa_pattern_visible is not None
            else classify_bayer_pattern(np.array([[0, 1], [1, 2]]), b"RGBG")
        )
        self._cached_path = raw_path
        self._cached_frame = frame
        self._cached_insp = insp
        self._cached_pattern = resolve_bayer_pattern(pattern)
        return frame, insp, self._cached_pattern

    @staticmethod
    def normalized_cfa(frame: RawFrame, pattern: tuple, *, dtype: str = "float32", require_levels: bool = False) -> ImageBuffer:
        """Prepare the visible CFA with the same radiometric operations as preview."""
        if require_levels and (frame.sensor.black_level_per_plane is None or frame.sensor.white_level_per_plane is None):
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
        buf = SubtractBlackOperator().execute(buf, {
            "visible_pattern": pattern, "black_per_plane": black,
            "white_per_plane": white, "target_dtype": dtype,
        }, ctx).buffer
        return NormalizePerPlaneOperator().execute(buf, {
            "visible_pattern": pattern, "white_per_plane": white,
            "b_max_per_plane": {k: float(v) for k, v in black.items()}, "target_dtype": dtype,
        }, ctx).buffer

    def render_fast_preview(
        self,
        raw_path: Path,
        *,
        manifest_path: Path | None = None,
        profile_path: Path | None = None,
        recipe_authorization: Any | None = None,
        wb_mode: Literal["evaluator", "measured", "camera"] = "camera",
        camera_neutral_override: tuple[float, float, float] | None = None,
        chart_tone_nodes: tuple[tuple[float, ...], tuple[float, ...]] | None = None,
        chart_exposure_gain: float | None = None,
        exposure_ev: float = 0.0,
        lca_enabled: bool = False,
    ) -> PreviewResult:
        """Run a fast float32 superpixel preview with WB/profile for GUI display (ARCH-002)."""
        frame, insp, pattern = self._load_frame(raw_path)
        buf = self.normalized_cfa(frame, pattern, require_levels=lca_enabled)

        lca_diagnostics = None
        if lca_enabled:
            from scientific_raw.optics.lca_adapter import analyze_lca

            buf, lca_result = analyze_lca(buf, pattern)
            lca_diagnostics = lca_result.to_dict()

        # Fast 2x2 superpixel demosaic in float32
        cam_rgb, _ = demosaic_superpixel(buf.data, pattern, dtype="float32")
        wb_applied = False
        calibrated_rgb = False
        xyz_d50: NDArray[np.float32] | None = None

        if manifest_path is not None or profile_path is not None:
            manifest, _, profile, _ = _resolve_profile_inputs(
                manifest_path,
                profile_path,
                sensor=frame.sensor,
                mode="standard",
            )
            if recipe_authorization is not None:
                from scientific_raw.workflows.pipeline import resolve_authorized_recipe_inputs

                if manifest_path is None or frame.source_sha256 is None:
                    raise ValueError(
                        tr_ui(
                            _CTX,
                            "preview.err_auth_missing",
                            "Authorization requires identified recipe and RAW",
                        )
                    )
                checked = resolve_authorized_recipe_inputs(manifest_path, frame.source_sha256,
                                                          recipe_authorization, sensor=frame.sensor, mode="standard")
                if checked[1] != recipe_authorization.manifest_sha256:
                    raise ValueError(
                        tr_ui(_CTX, "preview.err_recipe_cal_changed", "Recipe CAL has changed")
                    )
            else:
                require_manifest_capture(manifest, frame.source_sha256)
            if profile is not None:
                neutral = camera_neutral_override if camera_neutral_override is not None else _resolve_wb_neutral(
                    wb_mode, manifest=manifest, profile=profile, camera_whitebalance=insp.camera_whitebalance,
                )
                mat = compute_camera_to_xyz_d50_matrix(
                    profile,
                    camera_neutral=neutral,
                    mode="colorimetric",
                )
                xyz = evaluate_camera_rgb_to_xyz_d50(
                    cam_rgb,
                    mat,
                    dtype="float32",
                )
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
                    if exposure_ev != 0:
                        raise ValueError(
                            tr_ui(
                                _CTX,
                                "preview.err_gain_plus_ev",
                                "Chart tonal gain cannot be combined with preview exposure",
                            )
                        )
                    gain = float(chart_exposure_gain)
                    if not np.isfinite(gain) or gain <= 0.0:
                        raise ValueError(
                            tr_ui(
                                _CTX,
                                "preview.err_gain_positive",
                                "Tonal gain must be finite and positive",
                            )
                        )
                    xyz = (xyz.astype(np.float64) * gain).astype(np.float32)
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

        if (camera_neutral_override is not None or chart_tone_nodes is not None or chart_exposure_gain is not None) and not wb_applied:
            raise ValueError(
                tr_ui(_CTX, "preview.err_chart_requires_profile", "Chart adjustment requires a camera profile")
            )

        if not wb_applied and insp.camera_whitebalance is not None and len(insp.camera_whitebalance) >= 3:
            r_g, g_g, b_g = (
                float(insp.camera_whitebalance[0]),
                float(insp.camera_whitebalance[1]),
                float(insp.camera_whitebalance[2]),
            )
            if r_g > 0.0 and g_g > 0.0 and b_g > 0.0:
                gains = np.array([r_g / g_g, 1.0, b_g / g_g], dtype=np.float32)
                rgb = rgb * gains[None, None, :]
                wb_applied = True

        if exposure_ev != 0.0:
            ev_scale = np.float32(2.0**exposure_ev)
            rgb = rgb * ev_scale
            if xyz_d50 is not None:
                xyz_d50 = xyz_d50 * ev_scale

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
        )
