"""Phase 0 CPU acceleration: threading and caching must not change any value."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from scientific_raw.color.transforms import _apply_trc_block, apply_working_trc
from scientific_raw.core.errors import ScientificRawError
from scientific_raw.decoders import RawPyDecoder
from scientific_raw.execution import (
    limit_tile_threads,
    recommended_batch_workers,
    run_tiles,
    tile_threads,
)
from scientific_raw.reconstruction.demosaicing.algorithms.bilinear import demosaic_bilinear
from scientific_raw.reconstruction.demosaicing.algorithms.malvar2004 import demosaic_malvar2004
from scientific_raw.reconstruction.demosaicing.operators import _demosaic_tiled
from scientific_raw.reconstruction.demosaicing.patterns import BAYER_PATTERNS


@pytest.mark.parametrize("algorithm", [demosaic_bilinear, demosaic_malvar2004])
@pytest.mark.parametrize("dtype", ["float64", "float32"])
@pytest.mark.parametrize("name", sorted(BAYER_PATTERNS))
def test_threaded_tiles_equal_full_frame(algorithm, dtype, name) -> None:
    pattern = BAYER_PATTERNS[name]
    cfa = np.random.default_rng(1).random((1031, 1037)) * 1.2 - 0.1
    with limit_tile_threads(4):
        tiled, tile_count = _demosaic_tiled(algorithm, cfa, pattern, dtype, None)
    assert tile_count > 1
    np.testing.assert_array_equal(tiled, algorithm(cfa, pattern, dtype=dtype))


@pytest.mark.parametrize("color_space", ["srgb", "adobe_rgb", "prophoto", "gamma_2_2"])
def test_threaded_tone_curve_equals_single_block(color_space) -> None:
    rgb = np.random.default_rng(2).random((600, 600, 3)) * 1.4 - 0.2
    with limit_tile_threads(4):
        out = apply_working_trc(rgb, color_space)
    np.testing.assert_array_equal(out, _apply_trc_block(rgb, color_space))


def test_thread_limit_is_scoped_and_errors_propagate() -> None:
    default = tile_threads()
    with limit_tile_threads(1):
        assert tile_threads() == 1
    assert tile_threads() == default

    def _fail(item: int) -> None:
        raise ValueError(f"tile {item}")

    with pytest.raises(ValueError, match="tile"):
        run_tiles(_fail, range(4))


def test_recommended_workers_is_bounded_by_memory_and_cpu() -> None:
    gib = 1024**3
    pixels = 24_000_000
    assert recommended_batch_workers(pixels, available=2 * gib, cpus=16) == 1
    assert recommended_batch_workers(pixels, available=10 * gib, cpus=16) == 2
    assert recommended_batch_workers(pixels, available=64 * gib, cpus=16) == 4
    assert recommended_batch_workers(pixels, available=64 * gib, cpus=4) == 2
    assert recommended_batch_workers(0, available=64 * gib, cpus=16) == 1


def test_decode_rejects_stale_inspection(tmp_path: Path) -> None:
    raw = tmp_path / "changed.nef"
    raw.write_bytes(b"new bytes")

    class _Report:
        file_sha256 = "0" * 64

    with pytest.raises(ScientificRawError, match="changed after inspection"):
        RawPyDecoder().decode(raw, report=_Report())  # type: ignore[arg-type]


def test_preview_cache_reuses_camera_rgb_and_hands_out_copies(monkeypatch) -> None:
    from scientific_raw.gui import preview_service

    calls: list[int] = []
    real = preview_service.demosaic_superpixel

    def _counting(*args, **kwargs):
        calls.append(1)
        return real(*args, **kwargs)

    monkeypatch.setattr(preview_service, "demosaic_superpixel", _counting)
    service = preview_service.PreviewService()
    cfa = np.full((8, 8), 0.25, dtype=np.float32)
    monkeypatch.setattr(
        service, "normalized_cfa", lambda *a, **k: type("Buf", (), {"data": cfa})()
    )
    frame = object()
    pattern = BAYER_PATTERNS["RGGB"]
    first, _ = service._camera_rgb(frame, pattern, False)
    second, _ = service._camera_rgb(frame, pattern, False)
    assert first is second and len(calls) == 1
    assert not first.flags.writeable
    service._camera_rgb(object(), pattern, False)
    assert len(calls) == 2
    service.invalidate()
    service._camera_rgb(frame, pattern, False)
    assert len(calls) == 3


def test_batch_dialog_workers_auto_and_manual(tmp_path: Path, monkeypatch) -> None:
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication

    from scientific_raw.gui import batch_dialog
    from scientific_raw.gui.state import GuiSessionState

    app = QApplication.instance() or QApplication([])
    dialog = batch_dialog.BatchConfigDialog(GuiSessionState())
    for name in ("a.nef", "b.nef"):
        (tmp_path / name).write_bytes(b"x")

    class _Report:
        class geometry:
            visible_size = (6000, 4000)

    monkeypatch.setattr(batch_dialog, "inspect_raw_service", lambda _path: _Report())
    monkeypatch.setattr(batch_dialog, "recommended_batch_workers", lambda pixels: 2)
    assert dialog.workers_spin.value() == 0
    assert dialog._resolve_workers(tmp_path, False) == 2
    dialog.workers_spin.setValue(3)
    assert dialog._resolve_workers(tmp_path, False) == 3
    dialog.close()
    assert app is not None
