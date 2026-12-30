"""Capture and channel statistics with bounded memory."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

import numpy as np

from scientific_raw.core.buffers import (
    ImageBuffer,
    RawFrame,
)
from scientific_raw.execution.cancellation import (
    current_cancellation_token,
)
from scientific_raw.execution.memory_budget import (
    MemoryBudget,
    check_memory_budget,
)
from scientific_raw.execution.parallel import run_tiles, tile_threads


def _compute_raw_saturated_fraction(
    frame: RawFrame,
    pattern: tuple[tuple[str, str], tuple[str, str]],
) -> float | None:
    white = frame.sensor.white_level_per_plane
    data = frame.buffer.data
    if white is None or data.ndim != 2 or data.size == 0:
        return None
    sat_count = 0
    for r0 in range(2):
        for c0 in range(2):
            plane = pattern[r0][c0]
            if plane not in white:
                return None
            sat_count += int(np.count_nonzero(data[r0::2, c0::2] >= float(white[plane])))
    return float(sat_count / data.size)


def _compute_ev100(frame: RawFrame) -> float | None:
    cap = frame.capture
    if (
        cap.aperture_f_number is None
        or cap.exposure_time_s is None
        or cap.iso is None
        or cap.aperture_f_number <= 0
        or cap.exposure_time_s <= 0
        or cap.iso <= 0
    ):
        return None
    val = math.log2((cap.aperture_f_number**2) / cap.exposure_time_s) - math.log2(cap.iso / 100.0)
    return float(val) if math.isfinite(val) else None


_STATS_HISTOGRAM_BINS = 8192


_STATS_EXACT_COLLECT_LIMIT = 262_144


_STATS_CHUNK_TARGET_ELEMS = 262_144


_STATS_DISCRETE_ULP_SPAN = 256


@dataclass
class _RankTarget:
    channel: int
    rank: int
    lo: float
    hi: float
    mode: str = "histogram"
    value: float | None = None


def _row_worker_ranges(height: int, threads: int) -> list[tuple[int, int]]:
    n_workers = min(max(1, threads), max(1, height))
    step = (height + n_workers - 1) // n_workers
    return [(r, min(height, r + step)) for r in range(0, height, step)]


def _iter_array_blocks(
    arr: np.ndarray,
    row_start: int,
    row_end: int,
    chunk_elems: int,
    cancel_token: Any,
):
    _, width, channels = arr.shape
    row_elems = max(1, width * channels)
    if row_elems <= chunk_elems:
        step_rows = max(1, chunk_elems // row_elems)
        for r0 in range(row_start, row_end, step_rows):
            if cancel_token is not None and hasattr(cancel_token, "check"):
                cancel_token.check()
            yield np.asarray(arr[r0 : min(row_end, r0 + step_rows)], dtype=np.float64)
        return
    step_cols = max(1, chunk_elems // max(1, channels))
    for r0 in range(row_start, row_end):
        for c0 in range(0, width, step_cols):
            if cancel_token is not None and hasattr(cancel_token, "check"):
                cancel_token.check()
            yield np.asarray(arr[r0 : r0 + 1, c0 : min(width, c0 + step_cols)], dtype=np.float64)


def _finite_channel_values(block: np.ndarray, ch_idx: int) -> np.ndarray:
    ch = block[:, :, ch_idx]
    mask = np.isfinite(ch)
    if int(np.count_nonzero(mask)) == ch.size:
        return ch.ravel()
    return ch[mask]


def _is_discrete_ulp_span(lo: float, hi: float) -> bool:
    span = hi - lo
    if not math.isfinite(span):
        return False
    ulp = float(np.spacing(max(abs(lo), abs(hi), 1e-300)))
    return span <= _STATS_DISCRETE_ULP_SPAN * ulp


def _enumerate_discrete_floats(lo: float, hi: float) -> np.ndarray:
    vals = [lo]
    cur = lo
    while cur < hi and len(vals) <= _STATS_DISCRETE_ULP_SPAN + 2:
        nxt = math.nextafter(cur, math.inf)
        if nxt <= cur or nxt > hi:
            break
        vals.append(nxt)
        cur = nxt
    if vals[-1] < hi:
        vals.append(hi)
    return np.asarray(vals, dtype=np.float64)


def _scan_channel_extrema(
    arr: np.ndarray,
    ranges: list[tuple[int, int]],
    chunk_elems: int,
    cancel_token: Any,
) -> tuple[list[float], list[float], list[int]]:
    n_ch = arr.shape[2]
    worker_out: list[tuple[list[float], list[float], list[int]] | None] = [None] * len(ranges)

    def _run(worker_idx: int) -> None:
        r0, r1 = ranges[worker_idx]
        mins = [math.inf] * n_ch
        maxs = [-math.inf] * n_ch
        cnts = [0] * n_ch
        for block in _iter_array_blocks(arr, r0, r1, chunk_elems, cancel_token):
            for c in range(n_ch):
                vals = _finite_channel_values(block, c)
                if vals.size == 0:
                    continue
                cnts[c] += int(vals.size)
                vmin = float(np.min(vals))
                vmax = float(np.max(vals))
                if vmin < mins[c]:
                    mins[c] = vmin
                if vmax > maxs[c]:
                    maxs[c] = vmax
        worker_out[worker_idx] = (mins, maxs, cnts)

    run_tiles(_run, range(len(ranges)))
    g_mins = [math.inf] * n_ch
    g_maxs = [-math.inf] * n_ch
    g_cnts = [0] * n_ch
    for item in worker_out:
        assert item is not None
        mins, maxs, cnts = item
        for c in range(n_ch):
            g_cnts[c] += cnts[c]
            if mins[c] < g_mins[c]:
                g_mins[c] = mins[c]
            if maxs[c] > g_maxs[c]:
                g_maxs[c] = maxs[c]
    return g_mins, g_maxs, g_cnts


def _run_quantile_pass(
    arr: np.ndarray,
    targets: list[_RankTarget],
    ranges: list[tuple[int, int]],
    chunk_elems: int,
    collect_limit: int,
    cancel_token: Any,
) -> None:
    groups: dict[tuple[int, float, float, str], list[_RankTarget]] = {}
    for t in targets:
        if t.value is None:
            groups.setdefault((t.channel, t.lo, t.hi, t.mode), []).append(t)
    if not groups:
        return
    group_keys = list(groups.keys())
    discrete_grids: dict[int, np.ndarray] = {}
    for g_idx, (_, lo, hi, mode) in enumerate(group_keys):
        if mode == "discrete":
            discrete_grids[g_idx] = _enumerate_discrete_floats(lo, hi)

    worker_out: list[list[dict[str, Any]] | None] = [None] * len(ranges)

    def _run(worker_idx: int) -> None:
        r0, r1 = ranges[worker_idx]
        accum: list[dict[str, Any]] = []
        for g_idx, (_, _, _, mode) in enumerate(group_keys):
            if mode == "histogram":
                accum.append(
                    {
                        "below": 0,
                        "hist": np.zeros(_STATS_HISTOGRAM_BINS, dtype=np.int64),
                        "obs_min": math.inf,
                        "obs_max": -math.inf,
                    }
                )
            elif mode == "discrete":
                accum.append(
                    {
                        "below": 0,
                        "counts": np.zeros(discrete_grids[g_idx].size, dtype=np.int64),
                    }
                )
            else:
                accum.append(
                    {
                        "below": 0,
                        "chunks": [],
                        "collected": 0,
                        "overflowed": False,
                        "obs_min": math.inf,
                        "obs_max": -math.inf,
                    }
                )

        by_channel: dict[int, list[int]] = {}
        for g_idx, (ch_idx, _, _, _) in enumerate(group_keys):
            by_channel.setdefault(ch_idx, []).append(g_idx)

        for block in _iter_array_blocks(arr, r0, r1, chunk_elems, cancel_token):
            for ch_idx, g_indices in by_channel.items():
                vals = _finite_channel_values(block, ch_idx)
                if vals.size == 0:
                    continue
                for g_idx in g_indices:
                    _, lo, hi, mode = group_keys[g_idx]
                    st = accum[g_idx]
                    st["below"] += int(np.count_nonzero(vals < lo))
                    in_vals = vals[(vals >= lo) & (vals <= hi)]
                    if in_vals.size == 0:
                        continue
                    if mode == "histogram":
                        bmin = float(np.min(in_vals))
                        bmax = float(np.max(in_vals))
                        if bmin < st["obs_min"]:
                            st["obs_min"] = bmin
                        if bmax > st["obs_max"]:
                            st["obs_max"] = bmax
                        span = hi - lo
                        if not math.isfinite(span):
                            half_lo = 0.5 * lo
                            half_span = 0.5 * hi - half_lo
                            pos = ((0.5 * in_vals - half_lo) / half_span) * _STATS_HISTOGRAM_BINS
                        else:
                            inv_w = _STATS_HISTOGRAM_BINS / span
                            if math.isfinite(inv_w):
                                pos = (in_vals - lo) * inv_w
                            else:
                                pos = ((in_vals - lo) / span) * _STATS_HISTOGRAM_BINS
                        bins = np.clip(pos.astype(np.int64), 0, _STATS_HISTOGRAM_BINS - 1)
                        st["hist"] += np.bincount(bins, minlength=_STATS_HISTOGRAM_BINS)
                    elif mode == "discrete":
                        grid = discrete_grids[g_idx]
                        idx = np.clip(np.searchsorted(grid, in_vals, side="left"), 0, grid.size - 1)
                        st["counts"] += np.bincount(idx, minlength=grid.size)
                    else:
                        bmin = float(np.min(in_vals))
                        bmax = float(np.max(in_vals))
                        if bmin < st["obs_min"]:
                            st["obs_min"] = bmin
                        if bmax > st["obs_max"]:
                            st["obs_max"] = bmax
                        if not st["overflowed"]:
                            if st["collected"] + in_vals.size <= collect_limit:
                                st["chunks"].append(np.array(in_vals, dtype=np.float64, copy=True))
                                st["collected"] += int(in_vals.size)
                            else:
                                st["overflowed"] = True
                                st["chunks"].clear()
        worker_out[worker_idx] = accum

    run_tiles(_run, range(len(ranges)))

    for g_idx, g_key in enumerate(group_keys):
        _, lo, hi, mode = g_key
        g_targets = groups[g_key]
        total_below = sum(int(worker_out[w][g_idx]["below"]) for w in range(len(ranges)))  # type: ignore[index]

        if mode == "histogram":
            obs_min = min(float(worker_out[w][g_idx]["obs_min"]) for w in range(len(ranges)))  # type: ignore[index]
            obs_max = max(float(worker_out[w][g_idx]["obs_max"]) for w in range(len(ranges)))  # type: ignore[index]
            if obs_min >= obs_max:
                for t in g_targets:
                    t.lo = t.hi = obs_min
                    t.value = float(obs_min)
                continue
            total_hist = np.zeros(_STATS_HISTOGRAM_BINS, dtype=np.int64)
            for w in range(len(ranges)):
                total_hist += worker_out[w][g_idx]["hist"]  # type: ignore[index]
            cum = np.cumsum(total_hist)
            span = hi - lo
            use_halved = not math.isfinite(span)
            half_lo = 0.5 * lo
            half_span = (0.5 * hi - half_lo) if use_halved else 0.0
            ulp = float(np.spacing(max(abs(lo), abs(hi), 1e-300)))
            for t in g_targets:
                local_rank = max(0, min(int(cum[-1]) - 1, t.rank - total_below))
                b = int(np.searchsorted(cum, local_rank, side="right"))
                b_count = int(total_hist[b])
                f0 = b / _STATS_HISTOGRAM_BINS
                f1 = (b + 1) / _STATS_HISTOGRAM_BINS
                if use_halved:
                    raw_lo = 2.0 * (half_lo + f0 * half_span)
                    raw_hi = 2.0 * (half_lo + f1 * half_span)
                else:
                    raw_lo = lo + f0 * span
                    raw_hi = lo + f1 * span
                bin_w = max(0.0, raw_hi - raw_lo) if math.isfinite(raw_hi - raw_lo) else 0.0
                delta = 16.0 * ulp + 1e-12 * bin_w
                new_lo = max(lo, obs_min, raw_lo - delta)
                new_hi = min(hi, obs_max, raw_hi + delta)
                t.lo, t.hi = new_lo, new_hi
                if new_lo >= new_hi:
                    t.hi = new_lo
                    t.value = float(new_lo)
                elif _is_discrete_ulp_span(new_lo, new_hi):
                    t.mode = "discrete"
                elif b_count <= collect_limit // 2:
                    t.mode = "collect"
                else:
                    t.mode = "histogram"
        elif mode == "discrete":
            grid = discrete_grids[g_idx]
            total_counts = np.zeros(grid.size, dtype=np.int64)
            for w in range(len(ranges)):
                total_counts += worker_out[w][g_idx]["counts"]  # type: ignore[index]
            cum = np.cumsum(total_counts)
            for t in g_targets:
                local_rank = max(0, min(int(cum[-1]) - 1, t.rank - total_below))
                idx = int(np.searchsorted(cum, local_rank, side="right"))
                t.value = float(grid[idx])
        else:
            overflowed = any(
                bool(worker_out[w][g_idx]["overflowed"])
                for w in range(len(ranges))  # type: ignore[index]
            )
            total_collected = sum(
                int(worker_out[w][g_idx]["collected"]) for w in range(len(ranges))
            )  # type: ignore[index]
            if overflowed or total_collected > collect_limit:
                obs_min = min(float(worker_out[w][g_idx]["obs_min"]) for w in range(len(ranges)))  # type: ignore[index]
                obs_max = max(float(worker_out[w][g_idx]["obs_max"]) for w in range(len(ranges)))  # type: ignore[index]
                for t in g_targets:
                    t.lo, t.hi = obs_min, obs_max
                    if obs_min >= obs_max:
                        t.value = float(obs_min)
                    elif _is_discrete_ulp_span(obs_min, obs_max):
                        t.mode = "discrete"
                    else:
                        t.mode = "histogram"
                continue
            buf = (
                np.concatenate(
                    [c for w in range(len(ranges)) for c in worker_out[w][g_idx]["chunks"]]  # type: ignore[index]
                )
                if total_collected > 0
                else np.empty(0, dtype=np.float64)
            )
            if buf.size == 0:
                for t in g_targets:
                    t.value = float(lo)
                continue
            local_ranks = [max(0, min(buf.size - 1, t.rank - total_below)) for t in g_targets]
            partitioned = np.partition(buf, local_ranks)
            for t, lr in zip(g_targets, local_ranks, strict=True):
                t.value = float(partitioned[lr])


def _compute_channel_stats(
    buf: ImageBuffer,
    *,
    memory_budget: MemoryBudget | None = None,
) -> dict[str, dict[str, float]] | None:
    arr = np.asarray(buf.data)
    if arr.ndim != 3 or arr.size == 0:
        return None
    height, width, n_ch = arr.shape
    budget = memory_budget or MemoryBudget()
    threads = tile_threads()
    if budget.max_ram_bytes >= 64 * 1024 * 1024:
        chunk_elems = _STATS_CHUNK_TARGET_ELEMS
        collect_limit = _STATS_EXACT_COLLECT_LIMIT
        threads = min(threads, max(1, (height * width * n_ch) // chunk_elems))
    else:
        threads = 1
        chunk_elems = max(4096, min(_STATS_CHUNK_TARGET_ELEMS, budget.max_ram_bytes // 64))
        collect_limit = max(
            1024, min(_STATS_EXACT_COLLECT_LIMIT, budget.max_ram_bytes // (32 * max(1, n_ch)))
        )

    def _estimate_working_bytes(n_workers: int) -> int:
        # float64 block + finite mask + masked copy + per-target histogram/counts + collect buffer
        return (
            n_workers * (17 * chunk_elems + 2 * n_ch * _STATS_HISTOGRAM_BINS * 8)
            + n_ch * collect_limit * 8
        )

    if threads > 1 and _estimate_working_bytes(threads) > budget.max_ram_bytes:
        threads = 1
    check_memory_budget(_estimate_working_bytes(threads), budget)

    ranges = _row_worker_ranges(height, threads)
    cancel_token = current_cancellation_token()
    g_mins, g_maxs, g_cnts = _scan_channel_extrema(arr, ranges, chunk_elems, cancel_token)

    results: list[dict[str, float] | None] = [None] * n_ch
    targets: list[_RankTarget] = []
    channel_specs: dict[int, tuple[tuple[int, int, float], tuple[int, int, float]]] = {}

    for c in range(n_ch):
        cnt = g_cnts[c]
        if cnt == 0:
            continue
        c_min, c_max = g_mins[c], g_maxs[c]
        if cnt == 1 or c_min == c_max:
            results[c] = {"min": c_min, "max": c_max, "p01": c_min, "p99": c_min}
            continue
        pos01 = 0.01 * (cnt - 1)
        pos99 = 0.99 * (cnt - 1)
        k01_lo, k01_hi = int(math.floor(pos01)), int(math.ceil(pos01))
        k99_lo, k99_hi = int(math.floor(pos99)), int(math.ceil(pos99))
        channel_specs[c] = (
            (k01_lo, k01_hi, pos01 - k01_lo),
            (k99_lo, k99_hi, pos99 - k99_lo),
        )
        initial_mode = (
            "collect"
            if cnt <= collect_limit
            else ("discrete" if _is_discrete_ulp_span(c_min, c_max) else "histogram")
        )
        for rank in sorted({k01_lo, k01_hi, k99_lo, k99_hi}):
            targets.append(_RankTarget(channel=c, rank=rank, lo=c_min, hi=c_max, mode=initial_mode))

    while any(t.value is None for t in targets):
        _run_quantile_pass(arr, targets, ranges, chunk_elems, collect_limit, cancel_token)

    resolved = {(t.channel, t.rank): float(t.value) for t in targets if t.value is not None}
    for c, ((k01_lo, k01_hi, f01), (k99_lo, k99_hi, f99)) in channel_specs.items():
        v01_lo, v01_hi = resolved[(c, k01_lo)], resolved[(c, k01_hi)]
        v99_lo, v99_hi = resolved[(c, k99_lo)], resolved[(c, k99_hi)]
        results[c] = {
            "min": g_mins[c],
            "max": g_maxs[c],
            "p01": float(v01_lo + f01 * (v01_hi - v01_lo)),
            "p99": float(v99_lo + f99 * (v99_hi - v99_lo)),
        }

    channels = buf.descriptor.channels
    stats = {
        (channels[idx] if idx < len(channels) else f"ch{idx}"): result
        for idx, result in enumerate(results)
        if result is not None
    }
    return stats or None
