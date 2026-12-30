"""Build the analysed channel from a RAW file and run the detail analysis.

Shared by the GUI, the CLI and MCP. Two stages, whose values are not comparable:

* ``capture``: black, normalization and full-resolution demosaicing; camera green.
  No denoising, optics or profile.
* ``developed``: the whole development of the current settings; linear Y of XYZ D50.

Nothing here opens a network connection unless the noise settings already allow it.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
from scipy.ndimage import maximum_filter

from scientific_raw.core.buffers import ImageBuffer, close_array_memmap
from scientific_raw.core.errors import ErrorCode, ScientificRawError
from scientific_raw.core.metadata import Geometry
from scientific_raw.detail.engine import (
    DetailConfig,
    DetailResult,
    analyze_channel,
    cfa_noise_variance,
    measure_noise_transfer,
)
from scientific_raw.detail.noise_model import normalized_cfa, resolve_capture_noise
from scientific_raw.execution.device import compute_device

STAGES = ("capture", "developed")
CLIP_LEVEL = 0.99  # of the normalized white level: cameras clip slightly below it
_DISPLAY_MAX_EDGE = 4096
_LINEAR_DEMOSAICING = ("bilinear", "malvar2004")


@dataclass(frozen=True)
class DetailRequest:
    raw_path: Path
    stage: str = "capture"
    window: int = 128
    demosaicing: str = "malvar2004"
    demosaicing_params: dict[str, Any] = field(default_factory=dict)
    capture_sha256: str | None = None
    # Noise model of the capture stage.
    manifest_path: Path | None = None
    noise_source: str = "AUTO"
    noise_manual_model: dict[str, Any] | None = None
    noise_catalog: bool | str = "downloaded"
    # Arguments of ``develop_raw_service`` for the developed stage.
    develop_options: dict[str, Any] | None = None

    def fingerprint(self) -> str:
        """Changes whenever something that affects this stage changes."""
        used = asdict(self)
        if self.stage == "capture":
            used.pop("develop_options")
        else:
            for name in ("noise_source", "noise_manual_model", "noise_catalog"):
                used.pop(name)
        files = {}
        for name in ("raw_path", "manifest_path"):
            path = used.get(name)
            if path is not None and Path(path).is_file():
                stat = Path(path).stat()
                files[name] = [stat.st_size, stat.st_mtime_ns]
        encoded = json.dumps([used, files], sort_keys=True, default=str)
        return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


@dataclass
class DetailAnalysis:
    result: DetailResult
    preview: np.ndarray  # uint8 gray of the analysed channel, for display only
    preview_scale: int  # image pixels per preview pixel
    fingerprint: str
    stage: str


def request_from_state(state: Any, stage: str = "capture", window: int = 128) -> DetailRequest:
    """Snapshot of the session settings that the chosen stage depends on."""
    from scientific_raw.gui.state import (
        engine_color_source,
        lca_active,
        lca_options_from_parameters,
        lens_options_from_parameters,
        noise_options_from_parameters,
        sharpen_options_from_parameters,
    )

    if state.raw_path is None:
        raise ScientificRawError(ErrorCode.INVALID_PARAMETER, "Load a RAW file first")
    if stage not in STAGES:
        raise ScientificRawError(ErrorCode.INVALID_PARAMETER, f"Stage must be one of {STAGES}")
    p = state.params
    manual = None
    if p.denoise_source == "MANUAL":
        manual = {
            "model_type": "gaussian_constant",
            "channels": {
                phase: {
                    "variance": float(sigma) ** 2,
                    "usable_range": [float(p.denoise_signal_min), float(p.denoise_signal_max)],
                }
                for phase, sigma in zip(
                    ("R", "G1", "G2", "B"),
                    (p.denoise_sigma_r, p.denoise_sigma_g1, p.denoise_sigma_g2, p.denoise_sigma_b),
                    strict=True,
                )
            },
        }
    develop = None
    if stage == "developed":
        color_source = engine_color_source(state)
        if state.manifest_path is None and state.profile_path is None and color_source != "catalog":
            raise ScientificRawError(
                ErrorCode.MISSING_CALIBRATION_CONTEXT,
                "The developed stage needs a calibration profile",
            )
        evidence = {"wb": state.chart_wb_evidence, "tone": state.chart_tone_evidence}
        develop = json.loads(
            json.dumps(
                {
                    "demosaicing_params": p.demosaicing_params,
                    "lca_options": lca_options_from_parameters(p),
                    "lens_options": lens_options_from_parameters(p),
                    "noise_options": noise_options_from_parameters(p),
                    "sharpen_options": sharpen_options_from_parameters(p),
                }
            )
        )
        develop.update(
            {
                "manifest_path": state.manifest_path,
                "profile_path": state.profile_path,
                "color_source": color_source,
                "lca_enabled": lca_active(p),
                "mode": p.mode,
                "wb_mode": p.wb_mode,
                "apply_hue_sat_map": p.apply_hue_sat_map,
                "apply_look_table": p.apply_look_table,
                "apply_tone_curve": p.apply_tone_curve,
                "apply_baseline_exposure": p.apply_baseline_exposure,
                "exposure_ev": p.exposure_ev,
                "camera_neutral_override": state.chart_neutral,
                "chart_tone_nodes": state.chart_tone_nodes,
                "chart_exposure_gain": state.chart_exposure_gain,
                "chart_evidence": evidence if any(evidence.values()) else None,
                "noise_chart_regions": getattr(state, "noise_chart_regions", ()) or None,
                "noise_chart_capture_sha256": getattr(state, "noise_chart_capture_sha256", None),
                "target_dtype": p.target_dtype,
                "backend": compute_device(),
            }
        )
        authorization = getattr(state, "recipe_authorization", None)
        if authorization is not None:
            develop["recipe_authorization"] = authorization
    return DetailRequest(
        raw_path=state.raw_path,
        stage=stage,
        window=window,
        demosaicing=p.demosaicing,
        demosaicing_params=dict(p.demosaicing_params),
        capture_sha256=state.inspection.file_sha256 if state.inspection else None,
        manifest_path=state.manifest_path,
        noise_source=p.denoise_source,
        noise_manual_model=manual,
        noise_catalog=True if p.denoise_catalog else "downloaded",
        develop_options=develop,
    )


def run_detail_analysis(
    request: DetailRequest, *, scratch: Any = None, cancelled: Callable[[], bool] | None = None
) -> DetailAnalysis:
    """Analyse one stage of one capture. Raises ``InterruptedError`` if cancelled."""
    if request.stage not in STAGES:
        raise ScientificRawError(ErrorCode.INVALID_PARAMETER, f"Stage must be one of {STAGES}")
    if request.demosaicing == "superpixel":
        raise ScientificRawError(
            ErrorCode.INVALID_PARAMETER, "Detail analysis needs a full-resolution demosaicing"
        )
    config = DetailConfig(window=request.window)
    fingerprint = request.fingerprint()
    check = cancelled or (lambda: False)

    def stop_if_cancelled() -> None:
        if check():
            raise InterruptedError("detail analysis cancelled")

    stop_if_cancelled()
    run = _capture if request.stage == "capture" else _developed
    image, result = run(request, config, scratch, check, stop_if_cancelled)
    stop_if_cancelled()
    preview, scale = _display_image(image)
    return DetailAnalysis(
        result=result,
        preview=preview,
        preview_scale=scale,
        fingerprint=fingerprint,
        stage=request.stage,
    )


def _display_image(image: np.ndarray) -> tuple[np.ndarray, int]:
    scale = max(1, -(-max(image.shape) // _DISPLAY_MAX_EDGE))
    height, width = image.shape[0] // scale, image.shape[1] // scale
    small = image[: height * scale, : width * scale]
    if scale > 1:
        small = small.reshape(height, scale, width, scale).mean(axis=(1, 3))
    white = float(np.percentile(small[::4, ::4], 99.5))
    white = white if white > 0 else 1.0
    encoded = np.clip(np.nan_to_num(small) / white, 0.0, 1.0) ** (1 / 2.2)
    return np.rint(encoded * 255).astype(np.uint8), scale


def _file_sha256(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _capture(
    request: DetailRequest,
    config: DetailConfig,
    scratch: Any,
    check: Callable[[], bool],
    stop: Callable[[], None],
) -> tuple[np.ndarray, DetailResult]:
    from scientific_raw.decoders import RawPyDecoder
    from scientific_raw.reconstruction.demosaicing import reconstruct, resolve_bayer_pattern

    decoder = RawPyDecoder()
    inspection = decoder.inspect(request.raw_path)
    if request.capture_sha256 not in (None, inspection.file_sha256):
        raise ScientificRawError(ErrorCode.UNSUPPORTED_INPUT, "RAW file changed since inspection")
    if inspection.cfa_pattern_visible is None:
        raise ScientificRawError(ErrorCode.UNSUPPORTED_INPUT, "Detail analysis needs a Bayer RAW")
    frame = decoder.decode(request.raw_path, report=inspection, verify_hash=False)
    pattern = resolve_bayer_pattern(inspection.cfa_pattern_visible)
    if frame.sensor.black_level_per_plane is None or frame.sensor.white_level_per_plane is None:
        raise ScientificRawError(
            ErrorCode.MISSING_CALIBRATION_CONTEXT,
            "The capture does not declare black and white levels",
        )
    stop()
    cfa = normalized_cfa(frame, pattern)
    stop()

    algorithm = f"reconstruction.{request.demosaicing.removeprefix('reconstruction.')}"
    parameters = {
        "visible_pattern": pattern,
        "target_dtype": "float32",
        **request.demosaicing_params,
    }

    def green(buffer_in: ImageBuffer) -> np.ndarray:
        return np.ascontiguousarray(
            reconstruct(buffer_in, algorithm_id=algorithm, parameters=parameters).buffer.data[
                ..., 1
            ]
        )

    image = green(cfa)
    stop()
    clipped = cfa.data >= CLIP_LEVEL
    if cfa.masks is not None and cfa.masks.saturated is not None:
        clipped |= cfa.masks.saturated
    clipped = maximum_filter(clipped, size=5)  # reach of the demosaicing kernels

    channels, noise = _noise_model(request, frame, cfa, pattern)
    variance = transfer = None
    if channels is not None:
        variance = cfa_noise_variance(cfa.data, pattern, channels, config)

        def of_cfa(synthetic: np.ndarray) -> np.ndarray:
            height, width = synthetic.shape
            geometry = Geometry(
                visible_size=(width, height), visible_origin=cfa.descriptor.geometry.visible_origin
            )
            return green(
                ImageBuffer(
                    synthetic,
                    cfa.descriptor.model_copy(update={"geometry": geometry, "dtype": "float32"}),
                )
            )

        name = algorithm.removeprefix("reconstruction.")
        typical = float(np.sqrt(np.median(variance)))
        transfer = measure_noise_transfer(
            of_cfa, pattern, config, linear=name in _LINEAR_DEMOSAICING, sigma=typical
        )
        noise["status"] = "modelled" if transfer.exact else "approximate"
    stop()
    result = analyze_channel(
        image,
        config,
        clipped=clipped,
        noise_variance=variance,
        noise_transfer=transfer,
        cancelled=check,
    )
    result.provenance = {
        "stage": "capture",
        "channel": "camera_green",
        "sampling": "native",
        "demosaicing": algorithm,
        "demosaicing_params": request.demosaicing_params,
        "capture_sha256": inspection.file_sha256,
        "camera": f"{frame.sensor.camera_make or '?'} {frame.sensor.camera_model or '?'}",
        "iso": frame.capture.iso,
        "clip_level": CLIP_LEVEL,
        "noise": noise,
    }
    return image, result


def _noise_model(
    request: DetailRequest, frame: Any, cfa: ImageBuffer, pattern: tuple
) -> tuple[dict[str, Any] | None, dict[str, Any]]:
    """Per-phase noise parameters for this capture, and where they came from."""
    from scientific_raw.calibration.manifest import load_manifest_json
    from scientific_raw.provenance.develop_recipe import (
        load_recipe_payload,
        recipe_catalog_snapshot,
    )

    try:
        manifest = None
        path = request.manifest_path
        if path is not None:
            if path.suffix.lower() == ".recipe":
                manifest = load_recipe_payload(path).manifest
            else:
                manifest, _ = load_manifest_json(path)
        snapshot = recipe_catalog_snapshot(path)
    except (ScientificRawError, OSError, ValueError, KeyError, TypeError) as exc:
        return None, {"status": "unknown", "source": None, "reason": str(exc)}
    return resolve_capture_noise(
        frame,
        cfa,
        pattern,
        manifest=manifest,
        source=request.noise_source,
        manual_model=request.noise_manual_model,
        catalog=request.noise_catalog,
        snapshot=snapshot,
    )


def _developed(
    request: DetailRequest,
    config: DetailConfig,
    scratch: Any,
    check: Callable[[], bool],
    stop: Callable[[], None],
) -> tuple[np.ndarray, DetailResult]:
    from scientific_raw.workflows import develop_raw_service

    if request.develop_options is None or scratch is None:
        raise ScientificRawError(
            ErrorCode.INVALID_PARAMETER,
            "The developed stage needs development settings and a scratch folder",
        )
    if request.capture_sha256 not in (None, _file_sha256(request.raw_path)):
        raise ScientificRawError(ErrorCode.UNSUPPORTED_INPUT, "RAW file changed since inspection")

    class _Token:
        def check(self) -> None:
            stop()

        def is_cancelled(self) -> bool:
            return check()

    options = dict(request.develop_options)
    options.pop("demosaicing_params", None)
    with scratch.lease() as work:
        out, report, _ = develop_raw_service(
            request.raw_path,
            output_path=work / "detail.tif",
            scratch_directory=work,
            demosaicing=request.demosaicing,
            demosaicing_params=request.demosaicing_params,
            color_space="xyz_d50",
            encoding="float32",
            output_format="tiff",
            cancellation_token=_Token(),
            **options,
        )
        try:
            if report.profile_sha256 is None:
                raise ScientificRawError(
                    ErrorCode.MISSING_CALIBRATION_CONTEXT,
                    "The developed stage needs a calibration profile",
                )
            image = np.array(out.data[..., 1], dtype=np.float32)
            masks = out.masks
            clipped = invalid = None
            if masks is not None:
                if masks.saturated is not None and masks.saturated.shape == image.shape:
                    clipped = np.array(masks.saturated)
                    if masks.near_saturated is not None:
                        clipped |= masks.near_saturated
                    clipped = maximum_filter(clipped, size=5)
                if masks.invalid is not None and masks.invalid.shape == image.shape:
                    invalid = np.array(masks.invalid)
        finally:
            close_array_memmap(out.data)
    stop()
    result = analyze_channel(image, config, clipped=clipped, invalid=invalid, cancelled=check)
    if clipped is None:
        result.warnings.append("CLIPPING_MASK_UNAVAILABLE: clipped areas are not rejected")
    result.warnings.extend(str(w) for w in report.warnings)
    result.provenance = {
        "stage": "developed",
        "channel": "xyz_d50_y",
        "sampling": "native",
        "demosaicing": request.demosaicing,
        "demosaicing_params": request.demosaicing_params,
        "capture_sha256": request.capture_sha256,
        "recipe_sha256": getattr(report, "recipe_sha256", None),
        "manifest_sha256": getattr(report, "manifest_sha256", None),
        "profile_sha256": report.profile_sha256,
        "mode": options.get("mode"),
        "noise": {
            "status": "unknown",
            "source": None,
            "reason": "NOT_PROPAGATED_THROUGH_DEVELOPMENT",
        },
    }
    return image, result
