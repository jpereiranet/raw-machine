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
from scientific_raw.core.crop import FULL, crop_from_parameters, pixel_rect
from scientific_raw.core.errors import ErrorCode, ScientificRawError
from scientific_raw.core.framing import SENSOR_FRAMING, capture_framing
from scientific_raw.execution.cancellation import current_cancellation_token
from scientific_raw.gui.display_color import working_rgb_to_display_srgb
from scientific_raw.gui.state import (
    engine_color_source,
    noise_options_from_parameters,
    session_develop_arguments,
)
from scientific_raw.i18n import tr_ui
from scientific_raw.workflows import develop_raw_service

_CTX = "HfpService"


@dataclass(frozen=True)
class HfpRequest:
    raw_path: Path
    params: Any
    capture_sha256: str | None
    arguments: dict[str, Any]
    orientation: int = 0
    crop: tuple[float, float, float, float] | None = None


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
    return HfpRequest(
        raw_path=state.raw_path,
        params=params,
        capture_sha256=state.inspection.file_sha256 if state.inspection else None,
        arguments=session_develop_arguments(state, params),
        orientation=capture_framing(state.inspection).orientation,
        crop=crop_from_parameters(params),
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
            framing=SENSOR_FRAMING,  # turned on screen only
            scratch_directory=work,
            encoding="float32",
            output_format="tiff",
            **request.arguments,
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
                # The whole image is shown; the histogram counts only what is kept.
                size = (data.shape[1], data.shape[0])
                x0, y0, kept_w, kept_h = pixel_rect(request.crop or FULL, size)
                token = current_cancellation_token()
                for y in range(0, data.shape[0], 128):
                    # The develop published its temporary file: ask the token directly.
                    if token is not None and token.is_cancelled():
                        raise InterruptedError("HFP cancelled")
                    block = np.asarray(data[y : y + 128])
                    kept = block[max(y0 - y, 0) : max(y0 + kept_h - y, 0), x0 : x0 + kept_w]
                    below += int(np.count_nonzero(kept < 0))
                    above += int(np.count_nonzero(kept > 1))
                    total += kept.size
                    for index, name in enumerate(("r", "g", "b")):
                        counts[name] += np.histogram(
                            np.clip(kept[..., index], 0, 1), bins=256, range=(0, 1)
                        )[0]
                    luminance = (
                        0.2126 * kept[..., 0] + 0.7152 * kept[..., 1] + 0.0722 * kept[..., 2]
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
                    # width, height and the image are in sensor coordinates; shown turned.
                    "orientation_flip_code": request.orientation,
                    "crop": None if request.crop is None else list(request.crop),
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
            "pixels": kept_w * kept_h,
        }
        return HfpResult(image=image, metadata=metadata, histogram=histogram)
