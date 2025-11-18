"""Throughput plateau detection.

Responsibility
--------------
Detect the point, if any, at which throughput stops scaling with offered
load -- the classic "hockey stick" signature of a system that has hit some
internal limit.

Input model
-----------
Two aligned ``pandas.Series`` indexed by timestamp: a load-level proxy
(typically ``active_users``, falling back to elapsed time for tests that
don't report concurrency) and ``throughput_rps``. Plus
:class:`~perf_doctor.config.models.PlateauThresholds`.

Output model
------------
:class:`~perf_doctor.analysis.signals.PlateauSignal`.

Algorithm
---------
1. Pair up (load, throughput) observations and sort by load level.
2. Bin into ~8-10 quantile buckets of load (fewer for small datasets) and
   take the mean throughput per bucket -- this suppresses point-to-point
   noise and turns the question into "how does bucket-to-bucket throughput
   change as load increases".
3. Compute the throughput/load slope between consecutive buckets.
4. Establish a baseline growth rate from the first third of the slopes
   (the presumed linear-scaling regime).
5. Walk forward looking for a run of at least ``min_points_after``
   consecutive buckets whose slope-to-baseline ratio falls below
   ``min_growth_rate_ratio``. The first bucket of that run is reported as
   the plateau onset.

Limitations
-----------
- Requires a genuine load ramp (increasing load over the test); a
  constant-load soak test has no load axis to bin against and will not
  trigger this detector by design.
- Binning smooths out short-lived plateaus (e.g. a transient GC pause);
  this detector is tuned for sustained scaling limits, not brief blips.
- A plateau found here is a *symptom*, not a *cause* -- causal attribution
  is the job of the rule-based diagnosis engine, which uses this signal as
  one input among several.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from perf_doctor.analysis.signals import PlateauSignal
from perf_doctor.config.models import PlateauThresholds


def detect_throughput_plateau(
    load_level: pd.Series,
    throughput: pd.Series,
    thresholds: PlateauThresholds,
    metric: str = "throughput_rps",
) -> PlateauSignal:
    df = pd.DataFrame({"load": load_level, "throughput": throughput}).dropna()
    if len(df) < 6:
        return PlateauSignal(metric=metric, detected=False, note="insufficient_data")

    df = df.sort_values("load")
    if df["load"].nunique() < 4:
        return PlateauSignal(metric=metric, detected=False, note="load_not_variable")

    n_bins = min(10, max(4, len(df) // 5))
    try:
        df["bin"] = pd.qcut(df["load"], q=n_bins, duplicates="drop")
    except ValueError:
        return PlateauSignal(metric=metric, detected=False, note="load_not_variable")
    df = df.dropna(subset=["bin"])

    grouped = (
        df.groupby("bin", observed=True)
        .agg(load=("load", "mean"), throughput=("throughput", "mean"))
        .reset_index(drop=True)
    )
    times = df.groupby("bin", observed=True).apply(lambda g: g.index.min(), include_groups=False)
    grouped["time"] = times.to_numpy()

    if len(grouped) < 4:
        return PlateauSignal(metric=metric, detected=False, note="not_enough_load_levels")

    slopes = []
    for i in range(len(grouped) - 1):
        d_load = grouped["load"].iloc[i + 1] - grouped["load"].iloc[i]
        d_thr = grouped["throughput"].iloc[i + 1] - grouped["throughput"].iloc[i]
        slopes.append(d_thr / d_load if d_load != 0 else 0.0)

    baseline_n = max(1, len(slopes) // 3)
    baseline = float(np.mean(slopes[:baseline_n]))
    if baseline <= 0:
        return PlateauSignal(
            metric=metric,
            detected=False,
            baseline_growth_rate=baseline,
            note="no_positive_baseline_growth",
        )

    ratios = [s / baseline for s in slopes]
    min_points_after = thresholds.min_points_after

    for i in range(len(ratios)):
        window = ratios[i : i + min_points_after]
        if len(window) < min_points_after:
            break
        if all(r < thresholds.min_growth_rate_ratio for r in window):
            plateau_idx = i + 1
            post_rate = float(np.mean(window)) * baseline
            confidence = float(np.clip(1.0 - np.mean(window), 0.3, 0.95))
            return PlateauSignal(
                metric=metric,
                detected=True,
                plateau_start=pd.Timestamp(grouped["time"].iloc[plateau_idx]).to_pydatetime(),
                plateau_load_level=float(grouped["load"].iloc[plateau_idx]),
                plateau_throughput=float(grouped["throughput"].iloc[plateau_idx]),
                baseline_growth_rate=baseline,
                post_plateau_growth_rate=post_rate,
                confidence=confidence,
            )

    return PlateauSignal(
        metric=metric, detected=False, baseline_growth_rate=baseline, note="no_plateau_found"
    )
