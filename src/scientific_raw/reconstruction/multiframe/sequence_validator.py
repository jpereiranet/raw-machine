"""Sequence validation for multiframe and pixel-shift acquisitions (H10.2, PS-002, PS-T03)."""

from __future__ import annotations

from scientific_raw.core.buffers import RawSequence
from scientific_raw.core.domains import Layout
from scientific_raw.core.errors import ErrorCode, ScientificRawError
from scientific_raw.reconstruction.pixel_shift.protocol import CameraProtocol


def validate_pixel_shift_sequence(
    sequence: RawSequence,
    protocol: CameraProtocol,
) -> None:
    """Validate frame count, geometry, CFA pattern, exposure consistency, and uniqueness."""
    expected_n = len(protocol.shifts)
    if len(sequence.frames) != expected_n:
        raise ScientificRawError(
            ErrorCode.UNSUPPORTED_INPUT,
            (
                f"Protocol {protocol.protocol_id!r} requires {expected_n} frames, "
                f"got {len(sequence.frames)}"
            ),
            details={"expected": expected_n, "actual": len(sequence.frames)},
        )

    ref = sequence.frames[0]
    ref_shape = ref.buffer.data.shape
    ref_layout = ref.buffer.descriptor.layout
    ref_pattern = ref.sensor.cfa_pattern
    ref_model = ref.sensor.camera_model
    ref_iso = ref.capture.iso
    ref_exp = ref.capture.exposure_time_s
    ref_fnum = ref.capture.aperture_f_number

    if ref_layout != Layout.BAYER:
        raise ScientificRawError(
            ErrorCode.UNSUPPORTED_INPUT,
            f"Pixel-shift currently requires BAYER layout, got {ref_layout.value}",
        )

    seen_hashes: set[str] = set()
    for idx, frame in enumerate(sequence.frames):
        if frame.source_sha256 is not None:
            if frame.source_sha256 in seen_hashes:
                raise ScientificRawError(
                    ErrorCode.UNSUPPORTED_INPUT,
                    f"Duplicate frame hash detected at index {idx}: {frame.source_sha256}",
                )
            seen_hashes.add(frame.source_sha256)

        if frame.buffer.data.shape != ref_shape:
            raise ScientificRawError(
                ErrorCode.DOMAIN_MISMATCH,
                f"Frame {idx} shape {frame.buffer.data.shape} != reference {ref_shape}",
            )
        if frame.buffer.descriptor.layout != ref_layout:
            raise ScientificRawError(
                ErrorCode.DOMAIN_MISMATCH,
                f"Frame {idx} layout {frame.buffer.descriptor.layout} != {ref_layout}",
            )
        if frame.sensor.cfa_pattern != ref_pattern:
            raise ScientificRawError(
                ErrorCode.DOMAIN_MISMATCH,
                f"Frame {idx} CFA pattern {frame.sensor.cfa_pattern!r} != {ref_pattern!r}",
            )
        if ref_model is not None and frame.sensor.camera_model != ref_model:
            raise ScientificRawError(
                ErrorCode.DOMAIN_MISMATCH,
                f"Frame {idx} camera_model {frame.sensor.camera_model!r} != {ref_model!r}",
            )
        if ref_iso is not None and frame.capture.iso != ref_iso:
            raise ScientificRawError(
                ErrorCode.DOMAIN_MISMATCH,
                f"Frame {idx} ISO {frame.capture.iso} != {ref_iso}",
            )
        if ref_exp is not None and frame.capture.exposure_time_s != ref_exp:
            raise ScientificRawError(
                ErrorCode.DOMAIN_MISMATCH,
                f"Frame {idx} exposure_time_s {frame.capture.exposure_time_s} != {ref_exp}",
            )
        if ref_fnum is not None and frame.capture.aperture_f_number != ref_fnum:
            raise ScientificRawError(
                ErrorCode.DOMAIN_MISMATCH,
                f"Frame {idx} aperture_f_number {frame.capture.aperture_f_number} != {ref_fnum}",
            )
