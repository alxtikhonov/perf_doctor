"""Latency inflection detection.

Responsibility
--------------
Detect the "knee" in a latency-vs-load curve: the point where latency
starts growing much faster than it was growing before, which is the
latency-side counterpart of a throughput plateau and often precedes it.

Input model
-----------
Aligned ``load_level`` and ``latency`` series (any percentile -- callers
typically run this once per percentile of interest, e.g. p95 and p99), plus
:class:`~perf_doctor.config.models.InflectionThresholds`.

Output model
------------
:class:`~perf_doctor.analysis.signals.InflectionSignal`.

Algorithm
---------
1. Optionally smooth the latency series with a short rolling mean
   (``smoothing_window``) -- tail latencies are noisy point-to-point.
2. Bin by load level exactly as in plateau detection, and compute the
   latency slope between consecutive buckets.
3. Establish a baseline slope from the first third of buckets.
4. Walk forward for the first bucket whose slope is at least
   ``min_slope_ratio_increase`` times the baseline slope -- i.e. latency is
   growing meaningfully faster than it was in the presumed-healthy regime.

Limitations
-----------
- A negative or ~zero baseline slope (latency flat or falling early in the
  test) makes "N times faster" undefined; in that case the detector falls
  back to an absolute-growth check instead of a ratio.
- Like plateau detection, this needs a genuine load ramp to have an axis to
  bin against.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from perf_doctor.analysis.signals import InflectionSignal
from perf_doctor.config.models import InflectionThresholds


def detect_latency_inflection(
    load_level: pd.Series,
    latency: pd.Series,
    thresholds: InflectionThresholds,
    metric: str,
) -> InflectionSignal:
    df = pd.DataFrame({"load": load_level, "latency": latency}).dropna()
    if len(df) < 6:
        return InflectionSignal(metric=metric, detected=False, note="insufficient_data")

    df = df.sort_values("load")
    if thresholds.smoothing_window > 1:
        df["latency"] = df["latency"].rolling(thresholds.smoothing_window, min_periods=1).mean()

    if df["load"].nunique() < 4:
        return InflectionSignal(metric=metric, detected=False, note="load_not_variable")

    n_bins = min(10, max(4, len(df) // 5))
    try:
        df["bin"] = pd.qcut(df["load"], q=n_bins, duplicates="drop")
    except ValueError:
        return InflectionSignal(metric=metric, detected=False, note="load_not_variable")
    df = df.dropna(subset=["bin"])

    grouped = (
        df.groupby("bin", observed=True)
        .agg(load=("load", "mean"), latency=("latency", "mean"))
        .reset_index(drop=True)
    )
    times = df.groupby("bin", observed=True).apply(lambda g: g.index.min(), include_groups=False)
    grouped["time"] = times.to_numpy()

    if len(grouped) < 4:
        return InflectionSignal(metric=metric, detected=False, note="not_enough_load_levels")

    slopes = []
    for i in range(len(grouped) - 1):
        d_load = grouped["load"].iloc[i + 1] - grouped["load"].iloc[i]
        d_lat = grouped["latency"].iloc[i + 1] - grouped["latency"].iloc[i]
        slopes.append(d_lat / d_load if d_load != 0 else 0.0)

    baseline_n = max(1, len(slopes) // 3)
    baseline = float(np.mean(slopes[:baseline_n]))
    baseline_latency = float(grouped["latency"].iloc[: baseline_n + 1].mean()) or 1e-9
    min_points_after = thresholds.min_points_after

    for i in range(baseline_n, len(slopes)):
        window = slopes[i : i + min_points_after]
        if len(window) < min_points_after:
            break

        if baseline > 1e-9:
            ratios = [s / baseline for s in window]
            rate_ok = all(r >= thresholds.min_slope_ratio_increase for r in ratios)
            mean_ratio = float(np.mean(ratios))
        else:
            # Baseline was flat/falling: a ratio is undefined, so require the
            # window to be consistently increasing instead.
            rate_ok = all(s > 0 for s in window)
            mean_ratio = float("inf") if rate_ok else 0.0

        window_end_idx = min(len(grouped) - 1, i + min_points_after)
        latency_after_window = float(grouped["latency"].iloc[window_end_idx])
        relative_growth = (latency_after_window - baseline_latency) / baseline_latency
        # Sustained rate increase alone is not enough -- noisy-flat series can
        # produce short runs of "faster than baseline" slope by chance. Also
        # require the latency level itself to have moved meaningfully.
        magnitude_ok = relative_growth >= thresholds.min_relative_latency_growth

        if rate_ok and magnitude_ok:
            confidence = float(np.clip(0.5 + min(relative_growth, 1.0) * 0.4, 0.3, 0.95))
            return InflectionSignal(
                metric=metric,
                detected=True,
                inflection_start=pd.Timestamp(grouped["time"].iloc[i]).to_pydatetime(),
                inflection_load_level=float(grouped["load"].iloc[i]),
                latency_before=float(grouped["latency"].iloc[max(0, i - 1)]),
                latency_after=latency_after_window,
                slope_ratio=mean_ratio if mean_ratio != float("inf") else None,
                confidence=confidence,
            )

    return InflectionSignal(metric=metric, detected=False, note="no_inflection_found")
