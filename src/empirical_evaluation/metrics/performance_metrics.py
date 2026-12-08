"""
ProcuraX | Empirical Evaluation — Latency & Performance Measurement (ST2-VAL-001)
Distinguishes cold-start and warm execution distributions using time.perf_counter().
"""
from __future__ import annotations

import math
import statistics
import time
from typing import Any, Callable, Optional, Sequence, Tuple, TypeVar

from src.empirical_evaluation.models import LatencyStats

T = TypeVar("T")


def _percentile(sorted_values: Sequence[float], pct: float) -> Optional[float]:
    """Compute linear-interpolated percentile on sorted non-empty sequence."""
    if not sorted_values:
        return None
    if len(sorted_values) == 1:
        return round(sorted_values[0], 4)
    rank = (pct / 100.0) * (len(sorted_values) - 1)
    low_idx = int(math.floor(rank))
    high_idx = int(math.ceil(rank))
    if low_idx == high_idx:
        return round(sorted_values[low_idx], 4)
    fraction = rank - low_idx
    interp = sorted_values[low_idx] + fraction * (sorted_values[high_idx] - sorted_values[low_idx])
    return round(interp, 4)


def measure_execution(
    fn: Callable[..., T],
    *args: Any,
    **kwargs: Any,
) -> Tuple[Optional[T], float, Optional[BaseException]]:
    """Run fn(*args, **kwargs) and return (result, elapsed_ms, exception_if_any)."""
    t0 = time.perf_counter()
    try:
        res = fn(*args, **kwargs)
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 4)
        return res, elapsed_ms, None
    except BaseException as exc:  # noqa: BLE001 - intentional timing capture
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 4)
        return None, elapsed_ms, exc


def compute_latency_stats(
    component_name: str,
    durations_ms: Sequence[float],
    *,
    failure_count: int = 0,
) -> LatencyStats:
    """Compute cold-start, warm-execution, and aggregate latency distributions."""
    cleaned = [max(0.0, float(d)) for d in durations_ms]
    if not cleaned:
        return LatencyStats(
            component_name=component_name,
            sample_count=0,
            failure_count=failure_count,
        )

    cold_start_ms = round(cleaned[0], 4)
    warm_samples = sorted(cleaned[1:]) if len(cleaned) > 1 else []
    all_sorted = sorted(cleaned)

    return LatencyStats(
        component_name=component_name,
        sample_count=len(cleaned),
        failure_count=failure_count,
        cold_start_ms=cold_start_ms,
        warm_min_ms=round(warm_samples[0], 4) if warm_samples else None,
        warm_median_ms=round(statistics.median(warm_samples), 4) if warm_samples else None,
        warm_mean_ms=round(statistics.fmean(warm_samples), 4) if warm_samples else None,
        warm_p95_ms=_percentile(warm_samples, 95.0) if warm_samples else None,
        warm_max_ms=round(warm_samples[-1], 4) if warm_samples else None,
        all_min_ms=round(all_sorted[0], 4),
        all_median_ms=round(statistics.median(all_sorted), 4),
        all_mean_ms=round(statistics.fmean(all_sorted), 4),
        all_p95_ms=_percentile(all_sorted, 95.0),
        all_max_ms=round(all_sorted[-1], 4),
    )
