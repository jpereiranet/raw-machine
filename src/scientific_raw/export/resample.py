"""Post-demosaicing linear image resampling and transform.downsample operator."""

from __future__ import annotations

import math
from typing import Any

import numpy as np

from scientific_raw.core.buffers import ImageBuffer, MaskSet
from scientific_raw.core.domains import Domain, Layout
from scientific_raw.core.errors import ErrorCode, ScientificRawError
from scientific_raw.core.metadata import Geometry, ProcessingContext
from scientific_raw.export.validity import invalidity_summary, invalidity_warnings
from scientific_raw.registry.contracts import (
    ExecutionPlan,
    OperatorDescriptor,
    OperatorResult,
    ValidationReport,
    validate_operator_contract,
)

VALID_RESAMPLE_METHODS: tuple[str, ...] = ("area", "lanczos3", "bilinear")


def compute_target_dimensions(
    height: int,
    width: int,
    *,
    mode: str,
    value: float | int,
) -> tuple[int, int]:
    """Compute deterministic downsampled (height, width) without upscaling."""
    if height < 1 or width < 1:
        raise ScientificRawError(
            ErrorCode.INVALID_NUMERICAL_DOMAIN,
            f"Image dimensions must be positive, got ({height}, {width})",
        )
    if mode == "factor":
        if (
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or not math.isfinite(float(value))
            or float(value) <= 0.0
            or float(value) > 1.0
        ):
            raise ScientificRawError(
                ErrorCode.INVALID_PARAMETER,
                f"Downsample factor must be finite in (0, 1], got {value!r}",
            )
        factor = float(value)
        if factor == 1.0:
            return height, width
        out_h = max(1, min(height, int(round(height * factor))))
        out_w = max(1, min(width, int(round(width * factor))))
        return out_h, out_w

    if mode == "max_edge":
        if isinstance(value, bool) or not isinstance(value, int) or value < 1:
            raise ScientificRawError(
                ErrorCode.INVALID_PARAMETER,
                f"Downsample max_edge must be a positive integer, got {value!r}",
            )
        long_edge = max(height, width)
        if long_edge <= value:
            return height, width
        scale = float(value) / float(long_edge)
        out_h = max(1, min(height, int(round(height * scale))))
        out_w = max(1, min(width, int(round(width * scale))))
        return out_h, out_w

    raise ScientificRawError(
        ErrorCode.INVALID_PARAMETER,
        f"Unsupported resample mode {mode!r}; expected 'factor' or 'max_edge'",
    )


def _build_1d_taps(
    in_len: int,
    out_len: int,
    method: str,
) -> tuple[np.ndarray, np.ndarray]:
    """Build compact (out_len, max_taps) index and normalized float64 weight tables."""
    if in_len == out_len:
        idx = np.arange(out_len, dtype=np.intp)[:, None]
        w = np.ones((out_len, 1), dtype=np.float64)
        return idx, w

    scale_in_per_out = float(in_len) / float(out_len)
    scale_out_per_in = float(out_len) / float(in_len)

    tap_indices: list[np.ndarray] = []
    tap_weights: list[np.ndarray] = []
    max_taps = 1

    if method == "area":
        for i in range(out_len):
            x0 = i * scale_in_per_out
            x1 = (i + 1) * scale_in_per_out
            j0 = max(0, int(math.floor(x0)))
            j1 = min(in_len - 1, int(math.ceil(x1)) - 1)
            if j1 < j0:
                j0 = j1 = min(in_len - 1, max(0, int(round(0.5 * (x0 + x1) - 0.5))))
                idx = np.array([j0], dtype=np.intp)
                w = np.array([1.0], dtype=np.float64)
            else:
                idx = np.arange(j0, j1 + 1, dtype=np.intp)
                left = np.maximum(x0, idx.astype(np.float64))
                right = np.minimum(x1, idx.astype(np.float64) + 1.0)
                w = np.maximum(0.0, right - left)
                total = float(np.sum(w))
                w = w / total if total > 0.0 else np.full_like(w, 1.0 / len(w))
            tap_indices.append(idx)
            tap_weights.append(w)
            max_taps = max(max_taps, len(idx))

    elif method == "bilinear":
        for i in range(out_len):
            center = (i + 0.5) * scale_in_per_out - 0.5
            j0 = int(math.floor(center))
            frac = center - j0
            c0 = min(in_len - 1, max(0, j0))
            c1 = min(in_len - 1, max(0, j0 + 1))
            if c0 == c1:
                idx = np.array([c0], dtype=np.intp)
                w = np.array([1.0], dtype=np.float64)
            else:
                idx = np.array([c0, c1], dtype=np.intp)
                w = np.array([1.0 - frac, frac], dtype=np.float64)
            tap_indices.append(idx)
            tap_weights.append(w)
            max_taps = max(max_taps, len(idx))

    elif method == "lanczos3":
        a = 3.0
        filt_scale = min(1.0, scale_out_per_in)
        radius = a / filt_scale
        for i in range(out_len):
            center = (i + 0.5) * scale_in_per_out - 0.5
            j0 = max(0, int(math.ceil(center - radius)))
            j1 = min(in_len - 1, int(math.floor(center + radius)))
            if j1 < j0:
                c = min(in_len - 1, max(0, int(round(center))))
                idx = np.array([c], dtype=np.intp)
                w = np.array([1.0], dtype=np.float64)
            else:
                idx = np.arange(j0, j1 + 1, dtype=np.intp)
                d = (center - idx.astype(np.float64)) * filt_scale
                abs_d = np.abs(d)
                w = np.zeros_like(d, dtype=np.float64)
                zero_mask = abs_d < 1e-12
                nonzero_mask = (~zero_mask) & (abs_d < a)
                w[zero_mask] = 1.0
                if np.any(nonzero_mask):
                    dnz = d[nonzero_mask]
                    w[nonzero_mask] = (
                        a * np.sin(math.pi * dnz) * np.sin(math.pi * dnz / a)
                    ) / ((math.pi ** 2) * (dnz ** 2))
                keep = w != 0.0
                if not np.any(keep):
                    c = min(in_len - 1, max(0, int(round(center))))
                    idx = np.array([c], dtype=np.intp)
                    w = np.array([1.0], dtype=np.float64)
                else:
                    idx = idx[keep]
                    w = w[keep]
                    total = float(np.sum(w))
                    if total != 0.0:
                        w = w / total
            tap_indices.append(idx)
            tap_weights.append(w)
            max_taps = max(max_taps, len(idx))
    else:
        raise ScientificRawError(
            ErrorCode.INVALID_PARAMETER,
            f"Unsupported resample method {method!r}; expected one of {VALID_RESAMPLE_METHODS}",
        )

    idx_mat = np.zeros((out_len, max_taps), dtype=np.intp)
    w_mat = np.zeros((out_len, max_taps), dtype=np.float64)
    for i, (idx, w) in enumerate(zip(tap_indices, tap_weights, strict=True)):
        n = len(idx)
        idx_mat[i, :n] = idx
        w_mat[i, :n] = w
    return idx_mat, w_mat


def _apply_1d_taps_axis0(arr: np.ndarray, idx_mat: np.ndarray, w_mat: np.ndarray) -> np.ndarray:
    out_h = idx_mat.shape[0]
    max_taps = idx_mat.shape[1]
    out_shape = (out_h, *arr.shape[1:])
    acc = np.zeros(out_shape, dtype=np.float64)
    for k in range(max_taps):
        wk = w_mat[:, k]
        if not np.any(wk):
            continue
        view = arr[idx_mat[:, k]]
        if arr.ndim == 3:
            acc += view * wk[:, None, None]
        elif arr.ndim == 2:
            acc += view * wk[:, None]
        else:
            acc += view * wk
    return acc


def _apply_1d_taps_axis1(arr: np.ndarray, idx_mat: np.ndarray, w_mat: np.ndarray) -> np.ndarray:
    out_w = idx_mat.shape[0]
    max_taps = idx_mat.shape[1]
    out_shape = (arr.shape[0], out_w, *arr.shape[2:])
    acc = np.zeros(out_shape, dtype=np.float64)
    for k in range(max_taps):
        wk = w_mat[:, k]
        if not np.any(wk):
            continue
        view = arr[:, idx_mat[:, k]]
        if arr.ndim == 3:
            acc += view * wk[None, :, None]
        else:
            acc += view * wk[None, :]
    return acc


def _propagate_mask(
    mask: np.ndarray,
    idx_y: np.ndarray,
    w_y: np.ndarray,
    idx_x: np.ndarray,
    w_x: np.ndarray,
) -> np.ndarray:
    """Propagate boolean mask conservatively across separable resampling taps."""
    nz_y = w_y != 0.0
    out_y = np.zeros((idx_y.shape[0], mask.shape[1]), dtype=np.bool_)
    for k in range(idx_y.shape[1]):
        active = nz_y[:, k]
        if np.any(active):
            out_y |= mask[idx_y[:, k]] & active[:, None]

    nz_x = w_x != 0.0
    out_xy = np.zeros((idx_y.shape[0], idx_x.shape[0]), dtype=np.bool_)
    for k in range(idx_x.shape[1]):
        active = nz_x[:, k]
        if np.any(active):
            out_xy |= out_y[:, idx_x[:, k]] & active[None, :]
    return out_xy


def downsample_image(
    data: np.ndarray,
    *,
    mode: str = "factor",
    value: float | int = 1.0,
    method: str = "area",
    dtype: str = "float64",
    masks: MaskSet | None = None,
) -> tuple[np.ndarray, MaskSet | None, dict[str, Any]]:
    """Resample an (H, W, C) image in float64 reference precision with mask propagation."""
    if method not in VALID_RESAMPLE_METHODS:
        raise ScientificRawError(
            ErrorCode.INVALID_PARAMETER,
            f"Unsupported resample method {method!r}; expected one of {VALID_RESAMPLE_METHODS}",
        )
    if dtype not in ("float64", "float32"):
        raise ScientificRawError(
            ErrorCode.INVALID_PARAMETER,
            f"Unsupported target dtype {dtype!r}; expected 'float64' or 'float32'",
        )
    arr = np.asarray(data, dtype=np.float64)
    if arr.ndim != 3 or arr.shape[2] != 3:
        raise ScientificRawError(
            ErrorCode.UNSUPPORTED_INPUT,
            f"Resampling expects a 3-channel (H, W, 3) post-demosaicing buffer, got {arr.shape}",
        )

    in_h, in_w = arr.shape[:2]
    out_h, out_w = compute_target_dimensions(in_h, in_w, mode=mode, value=value)
    if (out_h, out_w) == (in_h, in_w):
        out_arr = arr.astype(np.float32, copy=True) if dtype == "float32" else arr.copy()
        out_masks = (
            MaskSet(
                saturated=masks.saturated.copy() if masks.saturated is not None else None,
                negative=(out_arr < 0.0).any(axis=-1),
                invalid=masks.invalid.copy() if masks.invalid is not None else None,
                near_saturated=(
                    masks.near_saturated.copy() if masks.near_saturated is not None else None
                ),
            )
            if masks is not None
            else MaskSet(negative=(out_arr < 0.0).any(axis=-1))
        )
        return (
            out_arr,
            out_masks,
            {
                "input_dimensions": [in_w, in_h],
                "output_dimensions": [out_w, out_h],
                "scale_x": 1.0,
                "scale_y": 1.0,
                "method": method,
                "identity": True,
            },
        )

    idx_y, w_y = _build_1d_taps(in_h, out_h, method)
    idx_x, w_x = _build_1d_taps(in_w, out_w, method)
    step_y = _apply_1d_taps_axis0(arr, idx_y, w_y)
    out_f64 = _apply_1d_taps_axis1(step_y, idx_x, w_x)
    out_arr = out_f64.astype(np.float32) if dtype == "float32" else out_f64

    out_masks = MaskSet(
        saturated=(
            _propagate_mask(masks.saturated, idx_y, w_y, idx_x, w_x)
            if masks is not None and masks.saturated is not None
            else None
        ),
        negative=(out_arr < 0.0).any(axis=-1),
        invalid=(
            _propagate_mask(masks.invalid, idx_y, w_y, idx_x, w_x)
            if masks is not None and masks.invalid is not None
            else None
        ),
        near_saturated=(
            _propagate_mask(masks.near_saturated, idx_y, w_y, idx_x, w_x)
            if masks is not None and masks.near_saturated is not None
            else None
        ),
    )
    diag = {
        "input_dimensions": [in_w, in_h],
        "output_dimensions": [out_w, out_h],
        "scale_x": float(out_w) / float(in_w),
        "scale_y": float(out_h) / float(in_h),
        "method": method,
        "identity": False,
    }
    return out_arr, out_masks, diag


class DownsampleOperator:
    """Post-demosaicing deterministic downsampling operator (transform.downsample)."""

    descriptor = OperatorDescriptor(
        operator_id="transform.downsample",
        version="1.0.0",
        category="transform",
        input_domains=(
            Domain.LINEAR_CAMERA_RGB,
            Domain.XYZ_D50,
            Domain.WORKING_LINEAR_RGB,
        ),
        output_domain=Domain.WORKING_LINEAR_RGB,
        supported_layouts=(Layout.LINEAR_RGB, Layout.XYZ, Layout.RGB),
        allowed_params=("mode", "value", "method", "target_dtype"),
        linear_operator=True,
        deterministic=True,
        internal_clipping=False,
        modifies_samples=True,
        resamples=True,
        inventory_ref="inventory/operators/transform.downsample.yaml",
    )

    def describe(self) -> OperatorDescriptor:
        return self.descriptor

    def validate(
        self,
        buffer: ImageBuffer,
        params: dict[str, Any],
        context: ProcessingContext,
    ) -> ValidationReport:
        report = validate_operator_contract(self.descriptor, buffer, params, context)
        if not report.valid:
            return report
        errors: list[ScientificRawError] = []
        mode = str(params.get("mode", "factor"))
        method = str(params.get("method", "area"))
        value = params.get("value", 1.0)
        target_dtype = str(params.get("target_dtype", context.reference_dtype))
        if method not in VALID_RESAMPLE_METHODS:
            errors.append(
                ScientificRawError(
                    ErrorCode.INVALID_PARAMETER,
                    f"Unsupported resample method {method!r}",
                )
            )
        if target_dtype not in ("float64", "float32"):
            errors.append(
                ScientificRawError(
                    ErrorCode.INVALID_PARAMETER,
                    f"Unsupported target_dtype {target_dtype!r}",
                )
            )
        if buffer.data.ndim != 3 or buffer.data.shape[2] != 3:
            errors.append(
                ScientificRawError(
                    ErrorCode.UNSUPPORTED_INPUT,
                    f"transform.downsample expects 3-channel (H, W, 3) input, got {buffer.data.shape}",
                )
            )
        else:
            try:
                compute_target_dimensions(
                    buffer.data.shape[0],
                    buffer.data.shape[1],
                    mode=mode,
                    value=value,
                )
            except ScientificRawError as exc:
                errors.append(exc)
        if errors:
            return ValidationReport(valid=False, errors=tuple(errors))
        return report

    def plan(
        self,
        buffer: ImageBuffer,
        params: dict[str, Any],
        context: ProcessingContext,
    ) -> ExecutionPlan:
        self.validate(buffer, params, context).raise_if_invalid()
        mode = str(params.get("mode", "factor"))
        method = str(params.get("method", "area"))
        value = params.get("value", 1.0)
        target_dtype = str(params.get("target_dtype", context.reference_dtype))
        out_h, out_w = compute_target_dimensions(
            buffer.data.shape[0],
            buffer.data.shape[1],
            mode=mode,
            value=value,
        )
        bytes_per_sample = 8 if target_dtype == "float64" else 4
        return ExecutionPlan(
            operator_id=self.descriptor.operator_id,
            version=self.descriptor.version,
            resolved_params={
                "mode": mode,
                "value": value,
                "method": method,
                "target_dtype": target_dtype,
            },
            input_domain=buffer.descriptor.domain,
            output_domain=buffer.descriptor.domain,
            target_dtype=target_dtype,
            estimated_memory_bytes=int(out_h * out_w * 3 * bytes_per_sample),
        )

    def execute(
        self,
        buffer: ImageBuffer,
        params: dict[str, Any],
        context: ProcessingContext,
    ) -> OperatorResult:
        plan = self.plan(buffer, params, context)
        mode = str(plan.resolved_params["mode"])
        value = plan.resolved_params["value"]
        method = str(plan.resolved_params["method"])
        target_dtype = str(plan.resolved_params["target_dtype"])

        out_arr, out_masks, diag = downsample_image(
            buffer.data,
            mode=mode,
            value=value,
            method=method,
            dtype=target_dtype,
            masks=buffer.masks,
        )
        out_h, out_w = out_arr.shape[:2]
        geom = (
            Geometry(
                visible_size=(out_w, out_h),
                visible_origin=(0, 0),
                full_size=None,
                orientation=buffer.descriptor.geometry.orientation,
                cfa_phase_offset_raw_full=None,
            )
            if buffer.descriptor.geometry is not None
            else Geometry(visible_size=(out_w, out_h))
        )
        out_desc = buffer.descriptor.model_copy(
            update={
                "geometry": geom,
                "dtype": target_dtype,
            }
        )
        out_buf = ImageBuffer(
            data=out_arr,
            descriptor=out_desc,
            masks=out_masks,
            applied_operations=(
                *buffer.applied_operations,
                f"{self.descriptor.operator_id}@{self.descriptor.version}",
            ),
            warnings=buffer.warnings,
        )
        diag.update(invalidity_summary(out_buf))
        return OperatorResult(
            buffer=out_buf,
            diagnostics=diag,
            warnings=invalidity_warnings(out_buf),
            resolved_params=dict(plan.resolved_params),
        )
