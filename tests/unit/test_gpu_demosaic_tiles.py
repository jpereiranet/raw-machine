"""Demosaicers shared by CPU and GPU: blocks must reproduce the whole frame."""

from __future__ import annotations

import numpy as np
import pytest

from scientific_raw.core.buffers import ImageBuffer
from scientific_raw.core.domains import CoordinateSystem, Domain, Layout, WhiteBalanceState
from scientific_raw.core.metadata import Geometry, ProcessingContext, SignalDescriptor
from scientific_raw.execution import gpu_kernels
from scientific_raw.execution.backend import gpu_status
from scientific_raw.reconstruction.demosaicing import operators

_PATTERNS = [(("R", "G1"), ("G2", "B")), (("G1", "B"), ("R", "G2"))]
_CASES = [
    (operators.Menon2007DemosaicOperator, {}),
    (operators.Menon2007DemosaicOperator, {"refining": False}),
    (operators.DcbDemosaicOperator, {}),
    (operators.DcbDemosaicOperator, {"iterations": 4}),
    (operators.MlriDemosaicOperator, {}),
    (operators.MlriDemosaicOperator, {"radius": 5}),
    (operators.AriDemosaicOperator, {}),
    (operators.AriDemosaicOperator, {"iterations": 4}),
    (operators.Vng4DemosaicOperator, {}),
    (operators.AhdDemosaicOperator, {}),
    (operators.Dlmmse2005DemosaicOperator, {"noise_variance": 1e-4}),
    (operators.Dlmmse2005DemosaicOperator, {"sigma": 4.0, "noise_variance": 1e-4}),
]


def _tolerance(operator: type) -> float:
    """float64 tolerance. The guided filters of ARI and MLRI (eps 1e-10) amplify the
    rounding of their running box sums on flat areas; wider halos do not remove it."""
    guided = (operators.AriDemosaicOperator, operators.MlriDemosaicOperator)
    return 1e-6 if operator in guided else 1e-9


def _mosaic(shape: tuple[int, int]) -> np.ndarray:
    """Noise with negatives, values above one and flat clipped areas."""
    cfa = np.random.default_rng(8).random(shape) * 1.3 - 0.1
    cfa[20 : shape[0] // 2, 30 : shape[1] // 2] = 1.0
    cfa[-40:, :50] = 0.0
    return cfa


@pytest.mark.parametrize("pattern", _PATTERNS)
@pytest.mark.parametrize(("operator", "params"), _CASES)
def test_blocks_match_whole_frame(operator: type, params: dict, pattern: tuple) -> None:
    cfa = _mosaic((150, 194))
    algorithm, halo, _ = operator()._kernel(pattern, params, "float64")
    got = gpu_kernels._tiled(np, np.asarray, algorithm, cfa, halo, "float64", tile=(48, 64))
    np.testing.assert_allclose(got, algorithm(cfa), rtol=0, atol=_tolerance(operator))


@pytest.mark.parametrize("sigma", [2.0, 4.0])
def test_dlmmse_blocks_with_a_whole_frame_noise_estimate(
    monkeypatch: pytest.MonkeyPatch, sigma: float
) -> None:
    """The automatic noise variance is one for the frame, so blocks show no steps."""

    def on_numpy(algorithm, cfa, *, halo, dtype, check=None, channels=3):
        return gpu_kernels._tiled(
            np, np.asarray, algorithm, cfa, halo, dtype, (48, 64), check, channels
        )

    monkeypatch.setattr(gpu_kernels, "demosaic_tiles", on_numpy)
    cfa = _mosaic((150, 194))
    cfa[:, 100:] += np.random.default_rng(9).random((150, 94)) * 0.5  # uneven noise
    operator = operators.Dlmmse2005DemosaicOperator()
    params = {"sigma": sigma}
    whole, _, _ = operator._kernel(_PATTERNS[0], params, "float64")
    algorithm, halo, _ = operator._block_kernel(cfa, _PATTERNS[0], params, "float64", None)
    got = on_numpy(algorithm, cfa, halo=halo, dtype="float64")
    np.testing.assert_allclose(got, whole(cfa), rtol=0, atol=1e-9)


@pytest.mark.skipif(not gpu_status()["available"], reason="no CUDA GPU")
@pytest.mark.parametrize("dtype", ["float64", "float32"])
@pytest.mark.parametrize("operator", sorted({case[0] for case in _CASES}, key=lambda c: c.__name__))
def test_gpu_operator_matches_cpu(operator: type, dtype: str) -> None:
    cfa = _mosaic((1100, 1300)).astype(dtype)  # more than one block each way
    buffer = ImageBuffer(
        data=cfa,
        descriptor=SignalDescriptor(
            domain=Domain.NORMALIZED_LINEAR_CFA,
            layout=Layout.BAYER,
            channels=("R", "G1", "G2", "B"),
            unit="dimensionless",
            encoding="linear",
            white_balance_state=WhiteBalanceState.UNBALANCED,
            coordinate_system=CoordinateSystem.RAW_VISIBLE,
            geometry=Geometry(visible_size=(cfa.shape[1], cfa.shape[0])),
            dtype=dtype,
        ),
    )
    params = {"visible_pattern": _PATTERNS[0], "target_dtype": dtype}
    cpu = operator().execute(buffer, params, ProcessingContext())
    gpu = operator().execute(buffer, params, ProcessingContext(metadata={"device": "gpu"}))
    assert gpu.diagnostics["backend"] == "gpu"
    assert gpu.diagnostics["compute_dtype"] == "float64"
    assert gpu.buffer.data.dtype == dtype
    tolerance = _tolerance(operator) if dtype == "float64" else 2e-6
    np.testing.assert_allclose(gpu.buffer.data, cpu.buffer.data, rtol=0, atol=tolerance)
