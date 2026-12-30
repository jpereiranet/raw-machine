"""High-fidelity display render using the existing export pipeline."""

from __future__ import annotations

import hashlib
import weakref
from copy import deepcopy
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from scientific_raw.core.buffers import close_array_memmap
from scientific_raw.core.errors import ErrorCode, ScientificRawError
from scientific_raw.execution.device import compute_device
from scientific_raw.gui.display_color import working_rgb_to_display_srgb
from scientific_raw.gui.state import (
    engine_color_source,
    lca_active,
    lca_options_from_parameters,
    lens_options_from_parameters,
    noise_options_from_parameters,
    sharpen_options_from_parameters,
)
from scientific_raw.i18n import tr_ui
from scientific_raw.workflows import develop_raw_service

_CTX = "HfpService"


@dataclass(frozen=True)
class HfpRequest:
    raw_path: Path
    manifest_path: Path | None
    profile_path: Path | None
    params: Any
    chart_neutral: Any
    chart_tone_nodes: Any
    chart_exposure_gain: Any
    chart_evidence: Any
    noise_regions: Any
    noise_capture: str | None
    capture_sha256: str | None
    recipe_authorization: Any = None
    color_source: str = "auto"


def capture_hfp_request(state: Any) -> HfpRequest:
    if state.raw_path is None:
        raise ValueError(
            tr_ui(_CTX, "hfp.err_load_raw", "Load a RAW file before generating preview")
        )
    params = deepcopy(state.params)
    if params.color_space not in ("srgb", "adobe_rgb", "prophoto"):
        raise ValueError(
            tr_ui(_CTX, "hfp.err_color_space", "Select sRGB, Adobe RGB, or ProPhoto RGB in Export")
        )
    if params.demosaicing == "superpixel":
        raise ValueError(
            tr_ui(_CTX, "hfp.err_demosaicing", "Select a full-resolution demosaicing for HFP")
        )
    color_source = engine_color_source(state)
    if state.manifest_path is None and state.profile_path is None and color_source != "catalog":
        raise ValueError(
            tr_ui(
                _CTX,
                "hfp.err_profile_required",
                "Preview requires a JSON or DCP calibration profile",
            )
        )
    options = noise_options_from_parameters(params)
    if options and params.target_dtype != "float64" and params.denoise_strength > 0:
        raise ValueError(
            tr_ui(_CTX, "hfp.err_float64_required", "CFA-NLM requires float64 precision")
        )
    evidence = {
        "wb": deepcopy(state.chart_wb_evidence),
        "tone": deepcopy(state.chart_tone_evidence),
    }
    return HfpRequest(
        raw_path=state.raw_path,
        manifest_path=state.manifest_path,
        profile_path=state.profile_path,
        color_source=color_source,
        params=params,
        chart_neutral=deepcopy(state.chart_neutral),
        chart_tone_nodes=deepcopy(state.chart_tone_nodes),
        chart_exposure_gain=state.chart_exposure_gain,
        chart_evidence=evidence if any(evidence.values()) else None,
        noise_regions=deepcopy(getattr(state, "noise_chart_regions", ())),
        noise_capture=getattr(state, "noise_chart_capture_sha256", None),
        capture_sha256=state.inspection.file_sha256 if state.inspection else None,
        recipe_authorization=getattr(state, "recipe_authorization", None),
    )


@dataclass
class HfpResult:
    image: np.memmap
    metadata: dict[str, Any]
    histogram: dict[str, Any]


def render_hfp_with_fallback(request: HfpRequest, scratch: Any) -> HfpResult | dict[str, Any]:
    """Report an incompatible binding without relaxing strict processing."""
    try:
        return render_hfp(request, scratch)
    except ScientificRawError as exc:
        if (
            exc.code != ErrorCode.PROFILE_SEMANTIC_MISMATCH
            or exc.message != "Calibration binding is incompatible in strict mode"
        ):
            raise
        return {
            "code": exc.code.value,
            "message": tr_ui(
                _CTX,
                "hfp.msg_blocked_strict",
                "HFP blocked: calibration is incompatible with capture in Calibrated (scientific) mode.",
            ),
            "checks": exc.details.get("checks", []),
            "fallback": "preview_existente",
            "action": tr_ui(
                _CTX,
                "hfp.msg_blocked_action",
                "Review the checks and select a compatible calibration.",
            ),
        }


def render_hfp(request: HfpRequest, scratch: Any) -> HfpResult:
    """Develop to temporary float TIFF and retain only a mapped display image."""
    p = request.params

    def verify_capture() -> None:
        if request.capture_sha256 is not None:
            with request.raw_path.open("rb") as stream:
                actual = hashlib.file_digest(stream, "sha256").hexdigest()
            if actual != request.capture_sha256:
                raise ValueError(
                    tr_ui(
                        _CTX,
                        "hfp.err_raw_changed",
                        "RAW file changed since inspection; reload it",
                    )
                )

    verify_capture()
    with scratch.lease() as work:
        out, report, _ = develop_raw_service(
            request.raw_path,
            output_path=work / "hfp.tif",
            scratch_directory=work,
            manifest_path=request.manifest_path,
            profile_path=request.profile_path,
            color_source=request.color_source,
            **(
                {"recipe_authorization": request.recipe_authorization}
                if request.recipe_authorization
                else {}
            ),
            demosaicing=p.demosaicing,
            demosaicing_params=p.demosaicing_params,
            lca_enabled=lca_active(p),
            lca_options=lca_options_from_parameters(p),
            lens_options=lens_options_from_parameters(p),
            noise_options=noise_options_from_parameters(p),
            noise_chart_regions=request.noise_regions,
            noise_chart_capture_sha256=request.noise_capture,
            encoding="float32",
            mode=p.mode,
            wb_mode=p.wb_mode,
            apply_hue_sat_map=p.apply_hue_sat_map,
            apply_look_table=p.apply_look_table,
            apply_tone_curve=p.apply_tone_curve,
            apply_baseline_exposure=p.apply_baseline_exposure,
            exposure_ev=p.exposure_ev,
            sharpen_options=sharpen_options_from_parameters(p),
            camera_neutral_override=request.chart_neutral,
            chart_tone_nodes=request.chart_tone_nodes,
            chart_exposure_gain=request.chart_exposure_gain,
            chart_evidence=request.chart_evidence,
            color_space=p.color_space,
            output_format="tiff",
            target_dtype=p.target_dtype,
            backend=compute_device(),
        )
        try:
            data = out.data
            verify_capture()
            if data.ndim != 3 or data.shape[2] != 3:
                raise ValueError(
                    tr_ui(
                        _CTX, "hfp.err_not_rgb", "Develop did not produce a three-channel RGB image"
                    )
                )
            lease = scratch.lease(kind="preview")
            directory = lease.__enter__()
            image = None
            try:
                image = np.lib.format.open_memmap(
                    directory / "hfp-display.npy",
                    mode="w+",
                    dtype=np.uint8,
                    shape=data.shape,
                )
                counts = {
                    name: np.zeros(256, dtype=np.int64) for name in ("r", "g", "b", "luminance")
                }
                below = above = total = 0
                for y in range(0, data.shape[0], 128):
                    block = np.asarray(data[y : y + 128])
                    below += int(np.count_nonzero(block < 0))
                    above += int(np.count_nonzero(block > 1))
                    total += block.size
                    for index, name in enumerate(("r", "g", "b")):
                        counts[name] += np.histogram(
                            np.clip(block[..., index], 0, 1), bins=256, range=(0, 1)
                        )[0]
                    luminance = (
                        0.2126 * block[..., 0] + 0.7152 * block[..., 1] + 0.0722 * block[..., 2]
                    )
                    counts["luminance"] += np.histogram(
                        np.clip(luminance, 0, 1), bins=256, range=(0, 1)
                    )[0]
                    rgb = working_rgb_to_display_srgb(block, p.color_space)
                    image[y : y + 128] = np.rint(rgb * 255).astype(np.uint8)
                image.flush()
                metadata = {
                    "width": int(data.shape[1]),
                    "height": int(data.shape[0]),
                    "working_space": p.color_space,
                    "display_space": "srgb_assumed",
                    "monitor_profile": "not_checked",
                    "capture_sha256": request.capture_sha256,
                    "demosaicing": p.demosaicing,
                    "precision": p.target_dtype,
                    "recipe_sha256": getattr(report, "recipe_sha256", None),
                    "manifest_sha256": getattr(report, "manifest_sha256", None),
                    "profile_sha256": getattr(report, "profile_sha256", None),
                    "warnings": list(report.warnings),
                    "storage": "scratch_memmap",
                }
            except BaseException:
                if image is not None:
                    image._mmap.close()
                lease.__exit__(None, None, None)
                raise
        finally:
            close_array_memmap(out.data)

        def release(handle: Any) -> None:
            handle.close()
            lease.__exit__(None, None, None)

        weakref.finalize(image, release, image._mmap)
        histogram = {
            "counts": {key: value.tolist() for key, value in counts.items()},
            "below_zero_fraction": below / total if total else 0.0,
            "above_one_fraction": above / total if total else 0.0,
            "space": p.color_space,
            "representation": "encoded_working_rgb",
            "pixels": int(data.shape[0] * data.shape[1]),
        }
        return HfpResult(image=image, metadata=metadata, histogram=histogram)
