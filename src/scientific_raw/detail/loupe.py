"""100 % view of the sharpening: the export development, sharpened on one crop only.

The whole image is developed once, up to XYZ D50, with every setting of the export and
amount 0; that run also measures the noise. Moving a sharpening control then only
repeats the sharpening of the crop, with the noise of the whole image, so the crop is
the same as the export's.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import numpy as np

from scientific_raw.color import xyz_d50_to_working_rgb
from scientific_raw.core.buffers import close_array_memmap
from scientific_raw.core.errors import ErrorCode, ScientificRawError
from scientific_raw.detail.service import DetailRequest, _file_sha256, request_from_state
from scientific_raw.detail.sharpen import (
    MARGIN,
    NoiseEstimate,
    SharpenSettings,
    _protected_mask,
    sharpen_xyz,
)
from scientific_raw.execution.cancellation import CallbackCancellationToken

SIZE = 512
MAX_SIZE = 2048


def loupe_request_from_state(state: Any) -> DetailRequest:
    """Snapshot of the development the loupe shows; sharpening controls are not part of it."""
    if state.params.mode != "standard":
        raise ScientificRawError(
            ErrorCode.CORRECTION_NOT_AUTHORIZED, "Sharpening applies only in Fine Tuning mode"
        )
    request = request_from_state(state, "developed")
    options = dict(request.develop_options or {})
    options["sharpen_options"] = {"amount": 0.0, "authorized": True}
    return replace(request, develop_options=options)


@dataclass
class LoupeBase:
    """Developed image before sharpening, mapped from a scratch folder."""

    xyz: np.ndarray
    protected: np.ndarray | None
    noise: NoiseEstimate
    fingerprint: str
    warnings: tuple[str, ...]
    _lease: Any = None

    @property
    def size(self) -> tuple[int, int]:
        """Height and width of the developed image."""
        return self.xyz.shape[0], self.xyz.shape[1]

    def box(
        self, x: int | None = None, y: int | None = None, size: int = SIZE
    ) -> tuple[int, int, int, int]:
        """``(left, top, width, height)`` of the crop centred on ``x, y``, inside the image."""
        if not 16 <= size <= MAX_SIZE:
            raise ScientificRawError(
                ErrorCode.INVALID_PARAMETER, f"Loupe size must be between 16 and {MAX_SIZE}"
            )
        height, width = self.size
        w, h = min(size, width), min(size, height)
        left = (width - w) // 2 if x is None else min(max(x - w // 2, 0), width - w)
        top = (height - h) // 2 if y is None else min(max(y - h // 2, 0), height - h)
        return left, top, w, h

    def original(self, box: tuple[int, int, int, int]) -> np.ndarray:
        left, top, width, height = box
        return np.asarray(self.xyz[top : top + height, left : left + width])

    def sharpened(
        self,
        box: tuple[int, int, int, int],
        settings: SharpenSettings,
        cancelled: Callable[[], None] | None = None,
    ) -> tuple[np.ndarray, dict[str, Any]]:
        """The crop as the export writes it, with its sharpening diagnostics."""
        left, top, width, height = box
        y0, x0 = max(top - MARGIN, 0), max(left - MARGIN, 0)
        area = (
            slice(y0, min(top + height + MARGIN, self.size[0])),
            slice(x0, min(left + width + MARGIN, self.size[1])),
        )
        out, diagnostics = sharpen_xyz(
            np.asarray(self.xyz[area]),
            settings,
            noise=self.noise,
            cancelled=cancelled,
            protected=None if self.protected is None else np.asarray(self.protected[area]),
        )
        return out[top - y0 : top - y0 + height, left - x0 : left - x0 + width], diagnostics

    def overview(self, max_side: int = 640) -> np.ndarray:
        """Whole image reduced by sampling, only to choose where to look."""
        step = max(1, -(-max(self.size) // max_side))
        return to_display(np.asarray(self.xyz[::step, ::step]))

    def close(self) -> None:
        for array in (self.xyz, self.protected):
            if array is not None:
                close_array_memmap(array)
        self.xyz, self.protected = np.zeros((0, 0, 3), np.float32), None
        if self._lease is not None:
            self._lease.__exit__(None, None, None)
            self._lease = None


def to_display(xyz: np.ndarray) -> np.ndarray:
    """8-bit sRGB of an XYZ D50 array, for the screen."""
    rgb = xyz_d50_to_working_rgb(xyz, color_space="srgb", apply_trc=True, dtype="float32")
    return np.rint(np.clip(np.nan_to_num(rgb), 0.0, 1.0) * 255.0).astype(np.uint8)


def build_loupe_base(
    request: DetailRequest, scratch: Any, cancelled: Callable[[], bool] | None = None
) -> LoupeBase:
    """Develop the whole image once. Raises ``InterruptedError`` if cancelled."""
    from scientific_raw.core.framing import SENSOR_FRAMING
    from scientific_raw.workflows import develop_raw_service

    check = cancelled or (lambda: False)

    def stop() -> None:
        if check():
            raise InterruptedError("loupe cancelled")

    if request.develop_options is None or scratch is None:
        raise ScientificRawError(
            ErrorCode.INVALID_PARAMETER, "The loupe needs development settings and a scratch folder"
        )
    fingerprint = request.fingerprint()
    if request.capture_sha256 not in (None, _file_sha256(request.raw_path)):
        raise ScientificRawError(ErrorCode.UNSUPPORTED_INPUT, "RAW file changed since inspection")
    options = dict(request.develop_options)
    options.pop("demosaicing_params", None)

    lease = scratch.lease(kind="preview")
    directory = Path(lease.__enter__())
    arrays: list[np.ndarray] = []
    try:
        with scratch.lease() as work:
            out, report, _ = develop_raw_service(
                request.raw_path,
                output_path=work / "loupe.tif",
                framing=SENSOR_FRAMING,  # turned on screen only
                scratch_directory=work,
                demosaicing=request.demosaicing,
                demosaicing_params=request.demosaicing_params,
                color_space="xyz_d50",
                encoding="float32",
                output_format="tiff",
                cancellation_token=CallbackCancellationToken(check, stop),
                **options,
            )
            try:
                step = next(s for s in report.steps if s.operator_id == "detail.sharpen")
                noise = NoiseEstimate.from_dict(step.diagnostics["noise_estimate"])
                xyz = np.memmap(
                    directory / "xyz.dat", dtype=np.float32, mode="w+", shape=out.data.shape
                )
                arrays.append(xyz)
                xyz[:] = out.data
                protected = _protected_mask(out.masks)
                stored = None
                if protected is not None and protected.shape == out.data.shape[:2]:
                    stored = np.memmap(
                        directory / "protected.dat", dtype=bool, mode="w+", shape=protected.shape
                    )
                    arrays.append(stored)
                    stored[:] = protected
            finally:
                close_array_memmap(out.data)
        stop()
    except BaseException:
        for array in arrays:
            close_array_memmap(array)
        lease.__exit__(None, None, None)
        raise
    return LoupeBase(xyz, stored, noise, fingerprint, tuple(str(w) for w in report.warnings), lease)
