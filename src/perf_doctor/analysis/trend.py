"""Monotonic trend detection.

Responsibility
--------------
Detect a statistically meaningful monotonic trend in a metric over time --
used for signals like growing queue depth, growing wait time, or growing
consumer lag, where the *direction and persistence* of change matters more
than any single threshold crossing.

Input model
-----------
A single metric ``pandas.Series`` indexed by timestamp, plus
:class:`~perf_doctor.config.models.TrendThresholds`.

Output model
------------
:class:`~perf_doctor.analysis.signals.TrendSignal`.

Algorithm
---------
1. Convert timestamps to elapsed seconds from the first observation.
2. Fit an ordinary least-squares line (``scipy.stats.linregress``) of value
   against elapsed time.
3. A trend is "detected" only if *both*:
   - the fit is statistically significant (p-value below
     ``significance_alpha``), and
   - the slope, projected across the observed duration, moves the metric by
     at least ``min_relative_slope`` of its mean value (guards against
     "significant but trivially small" trends in long, low-noise series).

Limitations
-----------
- Linear regression assumes a roughly linear trend; a metric that grows
  quadratically or in step-changes will still likely trip the significance
  test, but the reported slope is a coarse linear approximation, not a
  faithful model of the underlying shape.
- Autocorrelation in the residuals (very likely for real metrics) means the
  reported p-value is optimistic; it is used here as a coarse practical
  filter, not as a rigorous hypothesis test.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from scipy import stats

from perf_doctor.analysis.signals import TrendSignal
from perf_doctor.config.models import TrendThresholds


def detect_trend(series: pd.Series, thresholds: TrendThresholds, metric: str) -> TrendSignal:
    clean = series.dropna()
    if len(clean) < 4:
        return TrendSignal(metric=metric, detected=False, note="insufficient_data")

    t0 = clean.index[0]
    x = np.array([(ts - t0).total_seconds() for ts in clean.index], dtype=float)
    y = clean.to_numpy(dtype=float)

    if np.allclose(x, x[0]) or np.allclose(y, y[0]):
        return TrendSignal(metric=metric, detected=False, note="no_variation")

    result = stats.linregress(x, y)
    slope, r_value, p_value = float(result.slope), float(result.rvalue), float(result.pvalue)

    mean_y = float(np.mean(y))
    duration = x[-1] - x[0]
    if abs(mean_y) < 1e-9:
        relative_slope = float("inf") if abs(slope) > 1e-9 else 0.0
    else:
        relative_slope = abs(slope * duration / mean_y)

    significant = (
        p_value < thresholds.significance_alpha and relative_slope >= thresholds.min_relative_slope
    )
    direction = "increasing" if slope > 0 else "decreasing"
    confidence = float(np.clip(abs(r_value), 0.0, 0.95)) if significant else 0.0

    return TrendSignal(
        metric=metric,
        detected=significant,
        direction=direction if significant else None,
        slope=slope,
        r_value=r_value,
        p_value=p_value,
        relative_slope=relative_slope,
        confidence=confidence,
    )
