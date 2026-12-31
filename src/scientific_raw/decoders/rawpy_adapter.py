"""LibRaw/rawpy decoding adapter and RAW inspector (H02).

Strictly uses rawpy for raw CFA/metadata extraction only; never calls postprocess()
in the scientific pipeline (ADR-001, RAW-DEC-001).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np

from scientific_raw.core.buffers import ImageBuffer, RawFrame
from scientific_raw.core.domains import (
    CoordinateSystem,
    Domain,
    Layout,
    WhiteBalanceState,
)
from scientific_raw.core.errors import ErrorCode, ScientificRawError
from scientific_raw.core.metadata import (
    CaptureMetadata,
    Geometry,
    SensorMetadata,
    SignalDescriptor,
    StrictModel,
)
from scientific_raw.decoders.cfa import (
    CFA_PLANE_ORDER,
    cfa_pattern_to_string,
    classify_bayer_pattern,
    decode_color_desc,
    detect_layout,
    shift_bayer_pattern,
)
from scientific_raw.provenance.hashing import sha256_file


class RawInspectionReport(StrictModel):
    """Structured inspection output for a RAW file without running postprocess()."""

    file_name: str
    file_sha256: str
    capture: CaptureMetadata = CaptureMetadata()
    capture_metadata_sources: dict[str, str] = {}
    camera_make: str | None = None
    camera_model: str | None = None
    camera_model_exif: str | None = None
    decoder_name: str = "rawpy"
    rawpy_version: str
    libraw_version: str
    raw_type: str
    layout: Layout
    color_desc: str
    num_colors: int
    cfa_pattern_visible: tuple[tuple[str, str], tuple[str, str]] | None = None
    cfa_pattern_string: str | None = None
    geometry: Geometry
    black_level_per_plane: dict[str, float] | None = None
    white_level_per_plane: dict[str, float] | None = None
    camera_whitebalance: tuple[float, ...] | None = None
    daylight_whitebalance: tuple[float, ...] | None = None
    decoder_linearization_state: str = "libraw_unpacked_native_codes"
    known_operations: tuple[str, ...] = ("rawpy.imread_unpack",)


def _extract_bayer_levels(
    raw: Any,
    visible_pattern: tuple[tuple[str, str], tuple[str, str]],
    *,
    visible_raw_pattern: np.ndarray | None = None,
) -> tuple[dict[str, float], dict[str, float]]:
    """Map LibRaw black_level_per_channel and white_level to visible R/G1/G2/B."""
    pattern = (
        np.asarray(visible_raw_pattern)
        if visible_raw_pattern is not None
        else np.asarray(raw.raw_pattern)
    )
    black_arr = list(raw.black_level_per_channel)
    cam_white = getattr(raw, "camera_white_level_per_channel", None)
    scalar_white = float(raw.white_level)

    black_per_plane: dict[str, float] = {}
    white_per_plane: dict[str, float] = {}

    for r in range(2):
        for c in range(2):
            plane = visible_pattern[r][c]
            idx = int(pattern[r, c])
            black_per_plane[plane] = float(black_arr[idx]) if idx < len(black_arr) else 0.0
            if cam_white is not None and idx < len(cam_white) and cam_white[idx] > 0:
                white_per_plane[plane] = float(cam_white[idx])
            else:
                white_per_plane[plane] = scalar_white

    return (
        {p: black_per_plane[p] for p in CFA_PLANE_ORDER},
        {p: white_per_plane[p] for p in CFA_PLANE_ORDER},
    )


class RawPyDecoder:
    """Adapter around rawpy/LibRaw for inspection and raw CFA extraction."""

    def _open_rawpy(self, path: Path) -> Any:
        try:
            import rawpy
        except ImportError as exc:
            raise ScientificRawError(
                ErrorCode.UNSUPPORTED_INPUT,
                "rawpy is required for RAW decoding",
            ) from exc

        if not path.is_file():
            raise ScientificRawError(
                ErrorCode.UNSUPPORTED_INPUT,
                f"RAW file does not exist: {path}",
                details={"path": str(path)},
            )
        try:
            return rawpy, rawpy.imread(str(path))
        except Exception as exc:
            raise ScientificRawError(
                ErrorCode.UNSUPPORTED_INPUT,
                f"Failed to open RAW file with rawpy: {exc}",
                details={"path": str(path)},
            ) from exc

    def inspect(self, path: Path) -> RawInspectionReport:
        """Inspect RAW metadata, CFA layout, levels, and geometry."""
        rawpy_mod, raw = self._open_rawpy(path)
        file_hash = sha256_file(path)

        with raw:
            from scientific_raw.decoders.capture_metadata import read_capture_metadata

            capture, capture_sources, device = read_capture_metadata(path, raw)
            sizes = raw.sizes
            color_desc = decode_color_desc(raw.color_desc)
            num_colors = int(raw.num_colors)
            raw_pattern = getattr(raw, "raw_pattern", None)
            raw_type_val = getattr(raw, "raw_type", None)
            is_stack = (
                getattr(raw_type_val, "name", None) == "Stack"
                or raw_type_val == 1
                or str(raw_type_val).rsplit(".", 1)[-1] == "Stack"
            )
            is_rgb = bool(is_stack and num_colors == 3)

            layout = detect_layout(
                num_colors=num_colors,
                color_desc=color_desc,
                raw_pattern=raw_pattern,
                is_three_channel_rgb=is_rgb,
            )

            visible_pattern: tuple[tuple[str, str], tuple[str, str]] | None = None
            pattern_str: str | None = None
            black_levels: dict[str, float] | None = None
            white_levels: dict[str, float] | None = None

            left_margin = int(sizes.left_margin)
            top_margin = int(sizes.top_margin)
            phase_offset = (left_margin % 2, top_margin % 2) if layout == Layout.BAYER else (0, 0)

            if layout == Layout.BAYER and raw_pattern is not None:
                visible_raw_pattern = shift_bayer_pattern(
                    raw_pattern,
                    phase_x=phase_offset[0],
                    phase_y=phase_offset[1],
                )
                visible_pattern = classify_bayer_pattern(visible_raw_pattern, color_desc)
                pattern_str = cfa_pattern_to_string(visible_pattern)
                black_levels, white_levels = _extract_bayer_levels(
                    raw, visible_pattern, visible_raw_pattern=visible_raw_pattern
                )

            geometry = Geometry(
                visible_size=(int(sizes.width), int(sizes.height)),
                visible_origin=(left_margin, top_margin),
                full_size=(int(sizes.raw_width), int(sizes.raw_height)),
                orientation=int(getattr(sizes, "flip", 0)),
                cfa_phase_offset_raw_full=phase_offset,
            )

            cam_wb = (
                tuple(float(x) for x in raw.camera_whitebalance)
                if getattr(raw, "camera_whitebalance", None) is not None
                else None
            )
            day_wb = (
                tuple(float(x) for x in raw.daylight_whitebalance)
                if getattr(raw, "daylight_whitebalance", None) is not None
                else None
            )

            libraw_ver = getattr(rawpy_mod, "libraw_version", None)
            libraw_str = ".".join(str(x) for x in libraw_ver) if libraw_ver else "unknown"

            return RawInspectionReport(
                file_name=path.name,
                file_sha256=file_hash,
                capture=capture,
                capture_metadata_sources=capture_sources,
                **device,
                rawpy_version=str(getattr(rawpy_mod, "__version__", "unknown")),
                libraw_version=libraw_str,
                raw_type=str(raw.raw_type),
                layout=layout,
                color_desc=color_desc,
                num_colors=num_colors,
                cfa_pattern_visible=visible_pattern,
                cfa_pattern_string=pattern_str,
                geometry=geometry,
                black_level_per_plane=black_levels,
                white_level_per_plane=white_levels,
                camera_whitebalance=cam_wb,
                daylight_whitebalance=day_wb,
            )

    def decode(
        self,
        path: Path,
        *,
        report: RawInspectionReport | None = None,
        verify_hash: bool = True,
    ) -> RawFrame:
        """Decode RAW file into an immutable RawFrame without postprocessing.

        An inspection already made of this file may be passed to avoid repeating it;
        unless ``verify_hash=False``, the file SHA-256 is re-checked before decoding.
        """
        if report is None:
            report = self.inspect(path)
        elif verify_hash and sha256_file(path) != report.file_sha256:
            raise ScientificRawError(
                ErrorCode.UNSUPPORTED_INPUT,
                f"RAW file changed after inspection: {path.name}",
            )
        _, raw = self._open_rawpy(path)

        with raw:
            data = np.array(raw.raw_image_visible, copy=True)

        if report.layout == Layout.LINEAR_RGB:
            domain = Domain.LINEAR_CAMERA_RGB
            channels: tuple[str, ...] = ("R", "G", "B")
        elif report.layout == Layout.BAYER:
            domain = Domain.DECODED_CFA_DN
            channels = CFA_PLANE_ORDER
        elif report.layout == Layout.MONOCHROME:
            domain = Domain.DECODED_CFA_DN
            channels = ("Y",)
        else:
            domain = Domain.DECODED_CFA_DN
            channels = tuple(report.color_desc)

        descriptor = SignalDescriptor(
            domain=domain,
            layout=report.layout,
            channels=channels,
            unit="DN",
            encoding="raw_native",
            white_balance_state=WhiteBalanceState.UNBALANCED,
            coordinate_system=CoordinateSystem.RAW_VISIBLE,
            geometry=report.geometry,
            dtype=data.dtype.name,
        )
        buffer = ImageBuffer(
            data=data,
            descriptor=descriptor,
            applied_operations=("raw.decode@1.0.0",),
        )
        sensor = SensorMetadata(
            camera_make=report.camera_make,
            camera_model=report.camera_model,
            camera_model_exif=report.camera_model_exif,
            cfa_pattern=report.cfa_pattern_string,
            cfa_planes=CFA_PLANE_ORDER if report.layout == Layout.BAYER else None,
            black_level_per_plane=report.black_level_per_plane,
            white_level_per_plane=report.white_level_per_plane,
        )
        return RawFrame(
            buffer=buffer,
            sensor=sensor,
            capture=report.capture,
            source_sha256=report.file_sha256,
        )
