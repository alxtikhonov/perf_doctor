"""Resource saturation detection.

Responsibility
--------------
Determine whether a resource utilization metric (CPU %, connection pool
usage, thread pool usage, disk I/O, etc.) was sustained near its capacity
for a meaningful fraction of the observed window.

This module deliberately does **not** decide whether saturation is the
*cause* of a bottleneck -- see the module docstring in
``perf_doctor.diagnosis.rules`` for why "high utilization" alone is treated
as necessary-but-not-sufficient evidence.

Input model
-----------
A single metric ``pandas.Series`` plus an optional ``capacity`` (from the
architecture context, e.g. a connection pool's configured max size) and
:class:`~perf_doctor.config.models.SaturationThresholds`.

Output model
------------
:class:`~perf_doctor.analysis.signals.SaturationSignal`.

Algorithm
---------
1. If a capacity is known, convert the raw metric to a 0..1 utilization
   ratio (``value / capacity``). Otherwise the metric is assumed to already
   be a ratio (e.g. a `*_utilization` PromQL query in [0, 1]).
2. Mark each point saturated if its ratio is at or above the effective
   threshold (a per-metric override if configured, else the default).
3. Saturation is "detected" if the fraction of saturated points across the
   whole window is at or above ``sustained_fraction`` -- a handful of
   spikes is not saturation, a sustained plateau near capacity is.
4. Report the earliest point after which the *remaining* window stays at or
   above ``sustained_fraction`` saturated, as the practical onset time.

Limitations
-----------
- Without a declared capacity, "80% saturated" is only as meaningful as the
  PromQL query behind it; garbage in, garbage out.
- This detector has no concept of "headroom trend" (a resource climbing
  toward saturation but not there yet) -- that is the job of
  ``perf_doctor.analysis.trend``, used as a complementary signal.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from perf_doctor.analysis.signals import SaturationSignal
from perf_doctor.config.models import SaturationThresholds


def detect_saturation(
    series: pd.Series,
    thresholds: SaturationThresholds,
    metric: str,
    capacity: float | None = None,
) -> SaturationSignal:
    clean = series.dropna()
    if clean.empty:
        return SaturationSignal(metric=metric, detected=False, note="no_data")

    threshold_ratio = thresholds.per_metric_threshold.get(metric, thresholds.default_threshold_ratio)

    if capacity is not None and capacity > 0:
        ratio_series = clean / capacity
    else:
        ratio_series = clean

    is_saturated = ratio_series >= threshold_ratio
    saturated_fraction = float(is_saturated.mean())
    peak_ratio = float(ratio_series.max())
    detected = saturated_fraction >= thresholds.sustained_fraction

    saturation_start = None
    if detected:
        idxs = ratio_series.index
        for i in range(len(idxs)):
            remaining = is_saturated.iloc[i:]
            if float(remaining.mean()) >= thresholds.sustained_fraction:
                saturation_start = idxs[i]
                break

    confidence = float(np.clip(saturated_fraction, 0.2, 0.95)) if detected else 0.0

    return SaturationSignal(
        metric=metric,
        detected=detected,
        saturation_start=(
            pd.Timestamp(saturation_start).to_pydatetime() if saturation_start is not None else None
        ),
        saturated_fraction=saturated_fraction,
        peak_ratio=peak_ratio,
        threshold_ratio=threshold_ratio,
        confidence=confidence,
    )
