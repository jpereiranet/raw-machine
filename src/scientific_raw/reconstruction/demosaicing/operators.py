"""Registered Bayer demosaicing operators and reconstruct() interface (REC-002, H04)."""

from __future__ import annotations

from collections.abc import Callable
from functools import partial
from pathlib import Path
from typing import Any

import numpy as np

from scientific_raw.core.buffers import ImageBuffer, MaskSet
from scientific_raw.core.domains import CoordinateSystem, Domain, Layout
from scientific_raw.core.errors import ErrorCode, ScientificRawError
from scientific_raw.core.metadata import Geometry, ProcessingContext
from scientific_raw.execution import gpu_kernels
from scientific_raw.execution.cancellation import (
    active_cancellation_token,
    current_cancellation_token,
)
from scientific_raw.execution.gpu_kernels import GPU_DEMOSAICING
from scientific_raw.execution.memory_budget import current_memory_budget
from scientific_raw.execution.parallel import negative_mask
from scientific_raw.reconstruction.demosaicing.algorithms.ahd import (
    DEFAULT_AUXILIARY_RGB_TO_XYZ,
    DEFAULT_AUXILIARY_WHITE_XYZ,
    demosaic_ahd,
)
from scientific_raw.reconstruction.demosaicing.algorithms.ari import demosaic_ari
from scientific_raw.reconstruction.demosaicing.algorithms.bilinear import demosaic_bilinear
from scientific_raw.reconstruction.demosaicing.algorithms.dcb import demosaic_dcb
from scientific_raw.reconstruction.demosaicing.algorithms.dlmmse2005 import (
    demosaic_dlmmse2005,
    noise_variance_of,
    residual_magnitudes,
)
from scientific_raw.reconstruction.demosaicing.algorithms.malvar2004 import demosaic_malvar2004
from scientific_raw.reconstruction.demosaicing.algorithms.menon2007 import demosaic_menon2007
from scientific_raw.reconstruction.demosaicing.algorithms.mlri import demosaic_mlri
from scientific_raw.reconstruction.demosaicing.algorithms.superpixel import demosaic_superpixel
from scientific_raw.reconstruction.demosaicing.algorithms.vng4 import demosaic_vng4
from scientific_raw.reconstruction.demosaicing.patterns import resolve_bayer_pattern
from scientific_raw.registry.contracts import (
    ExecutionPlan,
    OperatorDescriptor,
    OperatorResult,
    ValidationReport,
    validate_operator_contract,
)
from scientific_raw.registry.registry import OperatorRegistry


class _BaseBayerDemosaicOperator:
    """Shared contract logic for H04 Bayer demosaicing operators."""

    descriptor: OperatorDescriptor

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
        if "visible_pattern" not in params:
            return ValidationReport(
                valid=False,
                errors=(
                    ScientificRawError(
                        ErrorCode.MISSING_CALIBRATION_CONTEXT,
                        "Parameter 'visible_pattern' is required for Bayer demosaicing",
                    ),
                ),
            )
        resolve_bayer_pattern(params["visible_pattern"])
        return report

    def plan(
        self,
        buffer: ImageBuffer,
        params: dict[str, Any],
        context: ProcessingContext,
    ) -> ExecutionPlan:
        self.validate(buffer, params, context).raise_if_invalid()
        target_dtype = str(params.get("target_dtype", context.reference_dtype))
        if target_dtype not in ("float64", "float32"):
            raise ScientificRawError(
                ErrorCode.INVALID_PARAMETER,
                f"Unsupported target_dtype {target_dtype!r}",
            )
        resolved = {"target_dtype": target_dtype}
        if "refining" in params:
            resolved["refining"] = bool(params["refining"])
        if "strict" in params:
            resolved["strict"] = bool(params["strict"])
        bytes_per_sample = 8 if target_dtype == "float64" else 4
        if params.get("memmap_path") is not None and self.descriptor.operator_id in (
            "reconstruction.bilinear",
            "reconstruction.malvar2004",
        ):
            h, w = buffer.data.shape[:2]
            est_bytes = int(min(h, 528) * min(w, 528) * 3 * bytes_per_sample * 3)
        else:
            est_bytes = int(buffer.data.size * 3 * bytes_per_sample)
        return ExecutionPlan(
            operator_id=self.descriptor.operator_id,
            version=self.descriptor.version,
            resolved_params=resolved,
            input_domain=buffer.descriptor.domain,
            output_domain=self.descriptor.output_domain,
            target_dtype=target_dtype,
            estimated_memory_bytes=est_bytes,
        )

    def _run_algorithm(
        self,
        arr: np.ndarray,
        pattern: tuple[tuple[str, str], tuple[str, str]],
        buffer: ImageBuffer,
        params: dict[str, Any],
        target_dtype: str,
    ) -> tuple[np.ndarray, MaskSet | None, dict[str, Any]]:
        raise NotImplementedError

    def execute(
        self,
        buffer: ImageBuffer,
        params: dict[str, Any],
        context: ProcessingContext,
    ) -> OperatorResult:
        plan = self.plan(buffer, params, context)
        pattern = resolve_bayer_pattern(params["visible_pattern"])
        target_dtype = plan.resolved_params["target_dtype"]

        step_warnings: tuple[str, ...] = ()
        operator_id = self.descriptor.operator_id
        cancel_token = context.metadata.get("cancellation_token") or context.metadata.get(
            "noise_cancellation_token"
        )
        # These compute in float64 on both devices, so the GPU serves either precision.
        kernel = (
            self._block_kernel
            if isinstance(self, _ArrayModuleDemosaicOperator)
            and context.metadata.get("device") == "gpu"
            else None
        )
        if kernel is not None:
            check = getattr(cancel_token, "check", None)
            algorithm, halo, diagnostics = kernel(buffer.data, pattern, params, target_dtype, check)
            rgb = gpu_kernels.demosaic_tiles(
                algorithm,
                buffer.data,
                halo=halo,
                dtype=target_dtype,
                check=check,
            )
            out_masks = _propagate_fullres_masks(buffer.masks, rgb)
            diagnostics = {
                **diagnostics,
                **gpu_kernels.gpu_diagnostics(),
                "compute_dtype": "float64",
            }
        elif context.metadata.get("backend") == "gpu" and operator_id in GPU_DEMOSAICING:
            rgb = gpu_kernels.demosaic(operator_id, buffer.data, pattern)
            radius = 2 if operator_id == "reconstruction.malvar2004" else 1
            out_masks = _propagate_fullres_masks(buffer.masks, rgb, invalid_radius=radius)
            diagnostics = {"scale": 1.0, **gpu_kernels.gpu_diagnostics()}
        else:
            if context.metadata.get("backend") == "gpu":
                step_warnings = (f"GPU_NOT_IMPLEMENTED_RAN_ON_CPU:{operator_id}",)
            with active_cancellation_token(cancel_token):
                rgb, out_masks, diagnostics = self._run_algorithm(
                    buffer.data, pattern, buffer, params, target_dtype
                )

        h_out, w_out = rgb.shape[:2]
        in_geom = buffer.descriptor.geometry
        out_geom = Geometry(
            visible_size=(w_out, h_out),
            visible_origin=in_geom.visible_origin if in_geom else (0, 0),
            full_size=in_geom.full_size if in_geom else None,
            orientation=in_geom.orientation if in_geom else 0,
        )
        out_desc = buffer.descriptor.model_copy(
            update={
                "domain": Domain.LINEAR_CAMERA_RGB,
                "layout": Layout.LINEAR_RGB,
                "channels": ("R", "G", "B"),
                "coordinate_system": CoordinateSystem.RECONSTRUCTED,
                "geometry": out_geom,
                "dtype": target_dtype,
            }
        )
        out_buf = ImageBuffer(
            data=rgb,
            descriptor=out_desc,
            masks=out_masks,
            applied_operations=(
                *buffer.applied_operations,
                f"{self.descriptor.operator_id}@{self.descriptor.version}",
            ),
            warnings=buffer.warnings,
        )
        return OperatorResult(buffer=out_buf, diagnostics=diagnostics, warnings=step_warnings)


def _propagate_fullres_masks(
    masks: MaskSet | None, rgb: np.ndarray, *, invalid_radius: int = 0
) -> MaskSet | None:
    """Propagate spatial masks to full-resolution RGB output without large temp arrays."""
    if masks is None:
        return None
    neg = negative_mask(rgb)
    invalid = masks.invalid
    if invalid is not None and invalid_radius:
        from scipy.ndimage import maximum_filter

        invalid = maximum_filter(invalid, size=2 * invalid_radius + 1, mode="nearest")
    return MaskSet(
        saturated=masks.saturated,
        negative=neg,
        invalid=invalid,
        near_saturated=masks.near_saturated,
    )


def _demosaic_tiled(
    algorithm: Callable[..., np.ndarray],
    arr: np.ndarray,
    pattern: tuple[tuple[str, str], tuple[str, str]],
    target_dtype: str,
    memmap_path: str | None,
) -> tuple[np.ndarray, int]:
    """Run a local linear demosaicer over phase-preserving tiles on the CPU threads.

    The halo exceeds the kernel radius and physical borders keep their own padding,
    so the result equals the full-frame evaluation.
    """
    from scientific_raw.execution import execute_tiled_bayer_to_rgb

    rgb, metrics = execute_tiled_bayer_to_rgb(
        arr,
        lambda sub: algorithm(sub, pattern, dtype=target_dtype),
        tile_size=(512, 512),
        halo=8,
        dtype=target_dtype,
        budget=current_memory_budget(),
        cancel_token=current_cancellation_token(),
        memmap_output_path=Path(memmap_path) if memmap_path is not None else None,
    )
    return rgb, metrics.tile_count


class _ArrayModuleDemosaicOperator(_BaseBayerDemosaicOperator):
    """Demosaicers whose algorithm runs unchanged on NumPy (whole frame) or CuPy (blocks)."""

    def _kernel(
        self,
        pattern: tuple[tuple[str, str], tuple[str, str]],
        params: dict[str, Any],
        target_dtype: str,
    ) -> tuple[Callable[[Any], Any], int, dict[str, Any]]:
        """``(algorithm of the CFA, halo in pixels for blocks, diagnostics)``."""
        raise NotImplementedError

    def _block_kernel(
        self,
        cfa: np.ndarray,
        pattern: tuple[tuple[str, str], tuple[str, str]],
        params: dict[str, Any],
        target_dtype: str,
        check: Callable[[], None] | None,
    ) -> tuple[Callable[[Any], Any], int, dict[str, Any]]:
        """``_kernel`` for a run by blocks; override to measure the whole frame first."""
        return self._kernel(pattern, params, target_dtype)

    def _run_algorithm(
        self,
        arr: np.ndarray,
        pattern: tuple[tuple[str, str], tuple[str, str]],
        buffer: ImageBuffer,
        params: dict[str, Any],
        target_dtype: str,
    ) -> tuple[np.ndarray, MaskSet | None, dict[str, Any]]:
        algorithm, _, diagnostics = self._kernel(pattern, params, target_dtype)
        rgb = algorithm(arr)
        return rgb, _propagate_fullres_masks(buffer.masks, rgb), diagnostics


class SuperpixelDemosaicOperator(_BaseBayerDemosaicOperator):
    """Half-resolution Bayer superpixel reference (REC-010)."""

    descriptor = OperatorDescriptor(
        operator_id="reconstruction.superpixel",
        version="1.0.0",
        category="reconstruction",
        input_domains=(Domain.NORMALIZED_LINEAR_CFA,),
        output_domain=Domain.LINEAR_CAMERA_RGB,
        supported_layouts=(Layout.BAYER,),
        allowed_params=("visible_pattern", "target_dtype", "strict"),
        linear_operator=True,
        deterministic=True,
        internal_clipping=False,
        modifies_samples=False,
        resamples=True,
        inventory_ref="inventory/algorithms/reconstruction.superpixel.yaml",
    )

    def _run_algorithm(
        self,
        arr: np.ndarray,
        pattern: tuple[tuple[str, str], tuple[str, str]],
        buffer: ImageBuffer,
        params: dict[str, Any],
        target_dtype: str,
    ) -> tuple[np.ndarray, MaskSet | None, dict[str, Any]]:
        strict = bool(params.get("strict", True))
        invalid_in = buffer.masks.invalid if buffer.masks is not None else None
        rgb, inv_out = demosaic_superpixel(
            arr, pattern, invalid_mask=invalid_in, strict=strict, dtype=target_dtype
        )
        masks = MaskSet(
            invalid=inv_out,
            negative=(rgb < 0.0).any(axis=-1),
        )
        return rgb, masks, {"scale": 0.5, "strict": strict, "green_merge": "EQUAL_CHANNEL_MEAN"}


class BilinearDemosaicOperator(_BaseBayerDemosaicOperator):
    """Per-channel bilinear Bayer interpolation (REC-011)."""

    descriptor = OperatorDescriptor(
        operator_id="reconstruction.bilinear",
        version="1.0.0",
        category="reconstruction",
        input_domains=(Domain.NORMALIZED_LINEAR_CFA,),
        output_domain=Domain.LINEAR_CAMERA_RGB,
        supported_layouts=(Layout.BAYER,),
        allowed_params=("visible_pattern", "target_dtype", "memmap_path"),
        linear_operator=True,
        deterministic=True,
        internal_clipping=False,
        modifies_samples=False,
        resamples=True,
        inventory_ref="inventory/algorithms/reconstruction.bilinear.yaml",
    )

    def _run_algorithm(
        self,
        arr: np.ndarray,
        pattern: tuple[tuple[str, str], tuple[str, str]],
        buffer: ImageBuffer,
        params: dict[str, Any],
        target_dtype: str,
    ) -> tuple[np.ndarray, MaskSet | None, dict[str, Any]]:
        rgb, tile_count = _demosaic_tiled(
            demosaic_bilinear, arr, pattern, target_dtype, params.get("memmap_path")
        )
        return (
            rgb,
            _propagate_fullres_masks(buffer.masks, rgb, invalid_radius=1),
            {"scale": 1.0, "tiled": tile_count > 1, "tile_count": tile_count},
        )


class Malvar2004DemosaicOperator(_BaseBayerDemosaicOperator):
    """Malvar-He-Cutler (2004) 5x5 linear Bayer demosaicing (REC-012)."""

    descriptor = OperatorDescriptor(
        operator_id="reconstruction.malvar2004",
        version="1.0.0",
        category="reconstruction",
        input_domains=(Domain.NORMALIZED_LINEAR_CFA,),
        output_domain=Domain.LINEAR_CAMERA_RGB,
        supported_layouts=(Layout.BAYER,),
        allowed_params=("visible_pattern", "target_dtype", "memmap_path"),
        linear_operator=True,
        deterministic=True,
        internal_clipping=False,
        modifies_samples=False,
        resamples=True,
        inventory_ref="inventory/algorithms/reconstruction.malvar2004.yaml",
    )

    def _run_algorithm(
        self,
        arr: np.ndarray,
        pattern: tuple[tuple[str, str], tuple[str, str]],
        buffer: ImageBuffer,
        params: dict[str, Any],
        target_dtype: str,
    ) -> tuple[np.ndarray, MaskSet | None, dict[str, Any]]:
        rgb, tile_count = _demosaic_tiled(
            demosaic_malvar2004, arr, pattern, target_dtype, params.get("memmap_path")
        )
        return (
            rgb,
            _propagate_fullres_masks(buffer.masks, rgb, invalid_radius=2),
            {"scale": 1.0, "halo_px": 2, "tiled": tile_count > 1, "tile_count": tile_count},
        )


class Menon2007DemosaicOperator(_ArrayModuleDemosaicOperator):
    """Menon et al. (2007) DDFAPD directional Bayer demosaicing (REC-013)."""

    descriptor = OperatorDescriptor(
        operator_id="reconstruction.menon2007",
        version="1.0.0",
        category="reconstruction",
        input_domains=(Domain.NORMALIZED_LINEAR_CFA,),
        output_domain=Domain.LINEAR_CAMERA_RGB,
        supported_layouts=(Layout.BAYER,),
        allowed_params=("visible_pattern", "target_dtype", "refining"),
        linear_operator=False,
        deterministic=True,
        internal_clipping=False,
        modifies_samples=False,
        resamples=True,
        inventory_ref="inventory/algorithms/reconstruction.menon2007.yaml",
    )

    def _kernel(
        self,
        pattern: tuple[tuple[str, str], tuple[str, str]],
        params: dict[str, Any],
        target_dtype: str,
    ) -> tuple[Callable[[Any], Any], int, dict[str, Any]]:
        refining = bool(params.get("refining", True))
        algorithm = partial(
            demosaic_menon2007, visible_pattern=pattern, refining=refining, dtype=target_dtype
        )
        return algorithm, 16, {"scale": 1.0, "refining": refining}


def register_h04_demosaicing(registry: OperatorRegistry) -> None:
    """Register all four H04 reference demosaicing operators."""
    registry.register(SuperpixelDemosaicOperator())
    registry.register(BilinearDemosaicOperator())
    registry.register(Malvar2004DemosaicOperator())
    registry.register(Menon2007DemosaicOperator())


class MlriDemosaicOperator(_ArrayModuleDemosaicOperator):
    """MLRI (Kiku et al. 2014 / Jin et al. 2021) guided residual Bayer demosaicing (H08.1)."""

    descriptor = OperatorDescriptor(
        operator_id="reconstruction.mlri",
        version="1.0.0",
        category="reconstruction",
        input_domains=(Domain.NORMALIZED_LINEAR_CFA,),
        output_domain=Domain.LINEAR_CAMERA_RGB,
        supported_layouts=(Layout.BAYER,),
        allowed_params=("visible_pattern", "target_dtype", "radius", "regularization"),
        linear_operator=False,
        deterministic=True,
        internal_clipping=False,
        modifies_samples=False,
        resamples=True,
        inventory_ref="inventory/algorithms/reconstruction.mlri.yaml",
    )

    def _kernel(
        self,
        pattern: tuple[tuple[str, str], tuple[str, str]],
        params: dict[str, Any],
        target_dtype: str,
    ) -> tuple[Callable[[Any], Any], int, dict[str, Any]]:
        radius = int(params.get("radius", 2))
        reg = float(params.get("regularization", 1e-10))
        algorithm = partial(
            demosaic_mlri,
            visible_pattern=pattern,
            radius=radius,
            regularization=reg,
            dtype=target_dtype,
        )
        halo = 4 * max(radius, 0) + 16
        return algorithm, halo, {"scale": 1.0, "radius": radius, "regularization": reg}


class Dlmmse2005DemosaicOperator(_ArrayModuleDemosaicOperator):
    """DLMMSE (Zhang & Wu 2005) directional LMMSE Bayer demosaicing (H08.2)."""

    descriptor = OperatorDescriptor(
        operator_id="reconstruction.dlmmse2005",
        version="1.0.0",
        category="reconstruction",
        input_domains=(Domain.NORMALIZED_LINEAR_CFA,),
        output_domain=Domain.LINEAR_CAMERA_RGB,
        supported_layouts=(Layout.BAYER,),
        allowed_params=("visible_pattern", "target_dtype", "sigma", "noise_variance"),
        linear_operator=False,
        deterministic=True,
        internal_clipping=False,
        modifies_samples=False,
        resamples=True,
        inventory_ref="inventory/algorithms/reconstruction.dlmmse2005.yaml",
    )

    def _kernel(
        self,
        pattern: tuple[tuple[str, str], tuple[str, str]],
        params: dict[str, Any],
        target_dtype: str,
    ) -> tuple[Callable[[Any], Any], int, dict[str, Any]]:
        sigma = float(params.get("sigma", 2.0))
        noise_var = (
            float(params["noise_variance"]) if params.get("noise_variance") is not None else None
        )
        algorithm = partial(
            demosaic_dlmmse2005,
            visible_pattern=pattern,
            sigma=sigma,
            noise_variance=noise_var,
            dtype=target_dtype,
        )
        # Reach: Gaussian of radius 4 sigma, a 9 px window and the color interpolation.
        halo = int(4.0 * sigma + 0.5) + 12
        halo += halo % 2
        return algorithm, halo, {"scale": 1.0, "sigma": sigma, "noise_variance": noise_var}

    def _block_kernel(
        self,
        cfa: np.ndarray,
        pattern: tuple[tuple[str, str], tuple[str, str]],
        params: dict[str, Any],
        target_dtype: str,
        check: Callable[[], None] | None,
    ) -> tuple[Callable[[Any], Any], int, dict[str, Any]]:
        algorithm, halo, diagnostics = self._kernel(pattern, params, target_dtype)
        if diagnostics["noise_variance"] is None:
            # The automatic estimate belongs to the whole frame, not to each block.
            magnitudes = gpu_kernels.demosaic_tiles(
                partial(residual_magnitudes, visible_pattern=pattern, sigma=diagnostics["sigma"]),
                cfa,
                halo=halo,
                dtype="float64",
                check=check,
                channels=2,
            )
            variances = (
                noise_variance_of(magnitudes[..., 0]),
                noise_variance_of(magnitudes[..., 1]),
            )
            algorithm = partial(
                demosaic_dlmmse2005,
                visible_pattern=pattern,
                sigma=diagnostics["sigma"],
                noise_variance=variances,
                dtype=target_dtype,
            )
        return algorithm, halo, diagnostics


class AriDemosaicOperator(_ArrayModuleDemosaicOperator):
    """ARI (Monno et al. 2017 / Jin et al. 2021) adaptive residual demosaicing (H08.3)."""

    descriptor = OperatorDescriptor(
        operator_id="reconstruction.ari",
        version="1.0.0",
        category="reconstruction",
        input_domains=(Domain.NORMALIZED_LINEAR_CFA,),
        output_domain=Domain.LINEAR_CAMERA_RGB,
        supported_layouts=(Layout.BAYER,),
        allowed_params=("visible_pattern", "target_dtype", "iterations", "regularization"),
        linear_operator=False,
        deterministic=True,
        internal_clipping=False,
        modifies_samples=False,
        resamples=True,
        inventory_ref="inventory/algorithms/reconstruction.ari.yaml",
    )

    def _kernel(
        self,
        pattern: tuple[tuple[str, str], tuple[str, str]],
        params: dict[str, Any],
        target_dtype: str,
    ) -> tuple[Callable[[Any], Any], int, dict[str, Any]]:
        iterations = int(params.get("iterations", 2))
        reg = float(params.get("regularization", 1e-10))
        algorithm = partial(
            demosaic_ari,
            visible_pattern=pattern,
            iterations=iterations,
            regularization=reg,
            dtype=target_dtype,
        )
        halo = 4 * (max(iterations, 1) + 1) + 16
        return algorithm, halo, {"scale": 1.0, "iterations": iterations, "regularization": reg}


class DcbDemosaicOperator(_ArrayModuleDemosaicOperator):
    """DCB float64 directional color blending Bayer demosaicing (H08.4)."""

    descriptor = OperatorDescriptor(
        operator_id="reconstruction.dcb",
        version="1.0.0",
        category="reconstruction",
        input_domains=(Domain.NORMALIZED_LINEAR_CFA,),
        output_domain=Domain.LINEAR_CAMERA_RGB,
        supported_layouts=(Layout.BAYER,),
        allowed_params=("visible_pattern", "target_dtype", "iterations"),
        linear_operator=False,
        deterministic=True,
        internal_clipping=False,
        modifies_samples=False,
        resamples=True,
        inventory_ref="inventory/algorithms/reconstruction.dcb.yaml",
    )

    def _kernel(
        self,
        pattern: tuple[tuple[str, str], tuple[str, str]],
        params: dict[str, Any],
        target_dtype: str,
    ) -> tuple[Callable[[Any], Any], int, dict[str, Any]]:
        iterations = int(params.get("iterations", 1))
        algorithm = partial(
            demosaic_dcb, visible_pattern=pattern, iterations=iterations, dtype=target_dtype
        )
        halo = 4 * max(iterations, 0) + 8
        return algorithm, halo, {"scale": 1.0, "iterations": iterations}


class AhdDemosaicOperator(_ArrayModuleDemosaicOperator):
    """AHD (Hirakawa & Parks 2005) with explicit auxiliary Lab homogeneity matrix (H08.5)."""

    descriptor = OperatorDescriptor(
        operator_id="reconstruction.ahd",
        version="1.0.1",
        category="reconstruction",
        input_domains=(Domain.NORMALIZED_LINEAR_CFA,),
        output_domain=Domain.LINEAR_CAMERA_RGB,
        supported_layouts=(Layout.BAYER,),
        allowed_params=("visible_pattern", "target_dtype", "auxiliary_matrix", "auxiliary_white"),
        linear_operator=False,
        deterministic=True,
        internal_clipping=False,
        modifies_samples=False,
        resamples=True,
        inventory_ref="inventory/algorithms/reconstruction.ahd.yaml",
    )

    def _kernel(
        self,
        pattern: tuple[tuple[str, str], tuple[str, str]],
        params: dict[str, Any],
        target_dtype: str,
    ) -> tuple[Callable[[Any], Any], int, dict[str, Any]]:
        aux_mat = params.get("auxiliary_matrix")
        aux_w = params.get("auxiliary_white")
        algorithm = partial(
            demosaic_ahd,
            visible_pattern=pattern,
            auxiliary_matrix=aux_mat,
            auxiliary_white=aux_w,
            dtype=target_dtype,
        )
        diagnostics = {
            "scale": 1.0,
            "auxiliary_matrix": (
                DEFAULT_AUXILIARY_RGB_TO_XYZ.tolist()
                if aux_mat is None
                else np.asarray(aux_mat).tolist()
            ),
            "auxiliary_white": (
                DEFAULT_AUXILIARY_WHITE_XYZ.tolist()
                if aux_w is None
                else np.asarray(aux_w).tolist()
            ),
        }
        return algorithm, 12, diagnostics


class Vng4DemosaicOperator(_ArrayModuleDemosaicOperator):
    """VNG4 4-phase (G1/G2 separate) Variable Number of Gradients (H08.6)."""

    descriptor = OperatorDescriptor(
        operator_id="reconstruction.vng4",
        version="1.0.0",
        category="reconstruction",
        input_domains=(Domain.NORMALIZED_LINEAR_CFA,),
        output_domain=Domain.LINEAR_CAMERA_RGB,
        supported_layouts=(Layout.BAYER,),
        allowed_params=("visible_pattern", "target_dtype", "k1", "k2"),
        linear_operator=False,
        deterministic=True,
        internal_clipping=False,
        modifies_samples=False,
        resamples=True,
        inventory_ref="inventory/algorithms/reconstruction.vng4.yaml",
    )

    def _kernel(
        self,
        pattern: tuple[tuple[str, str], tuple[str, str]],
        params: dict[str, Any],
        target_dtype: str,
    ) -> tuple[Callable[[Any], Any], int, dict[str, Any]]:
        k1 = float(params.get("k1", 1.5))
        k2 = float(params.get("k2", 0.5))
        algorithm = partial(
            demosaic_vng4, visible_pattern=pattern, k1=k1, k2=k2, dtype=target_dtype
        )
        return algorithm, 8, {"scale": 1.0, "k1": k1, "k2": k2, "g1_g2_separate": True}


def register_h08_demosaicing(registry: OperatorRegistry) -> None:
    """Register all six H08 advanced demosaicing operators."""
    registry.register(MlriDemosaicOperator())
    registry.register(Dlmmse2005DemosaicOperator())
    registry.register(AriDemosaicOperator())
    registry.register(DcbDemosaicOperator())
    registry.register(AhdDemosaicOperator())
    registry.register(Vng4DemosaicOperator())


def register_all_demosaicing(registry: OperatorRegistry) -> None:
    """Register both H04 reference and H08 advanced demosaicing operators."""
    register_h04_demosaicing(registry)
    register_h08_demosaicing(registry)


def reconstruct(
    cfa_buffer: ImageBuffer,
    *,
    algorithm_id: str = "reconstruction.malvar2004",
    parameters: dict[str, Any] | None = None,
    backend: str = "numpy",
    policy: str = "strict",
) -> OperatorResult:
    """High-level reconstruction entry point matching SR-SPEC-REC REC-002."""
    if backend != "numpy":
        raise ScientificRawError(
            ErrorCode.INVALID_PARAMETER,
            f"Unsupported backend {backend!r}; only 'numpy' is implemented",
        )
    registry = OperatorRegistry()
    register_all_demosaicing(registry)
    op = registry.get(algorithm_id)
    ctx = ProcessingContext(mode="strict" if policy == "strict" else "standard")
    return op.execute(cfa_buffer, parameters or {}, ctx)
