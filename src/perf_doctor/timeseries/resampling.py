"""Low-level resampling primitives.

Responsibility
--------------
Resample a single ``pandas.Series`` onto a regular time grid, and fill small
gaps without fabricating data across large ones.

Input model
-----------
A ``pandas.Series`` indexed by (not necessarily regular) UTC timestamps.

Output model
------------
A ``pandas.Series`` indexed by a regular ``DatetimeIndex`` at the requested
frequency.

Algorithm
---------
1. Resample with ``.mean()`` over each bucket -- appropriate for both
   load-test aggregates (already averages/rates per interval) and
   Prometheus range-query samples (instantaneous gauge/rate samples).
2. Linearly interpolate gaps up to ``interpolation_limit`` consecutive
   missing buckets. Longer gaps are left as ``NaN`` rather than
   interpolated or forward-filled -- silently bridging a multi-minute
   monitoring outage would let the analysis engine draw conclusions from
   fabricated data.

Limitations
-----------
Mean aggregation is a simplification: a p99 latency series resampled with
``.mean()`` is "the mean of the p99s in this bucket", not a recomputed p99
over raw requests. This is a known, documented approximation -- recomputing
true percentiles across resampled buckets would require the raw
observations, which load-test tools generally do not expose in their
aggregate output formats.
"""

from __future__ import annotations

import pandas as pd


def resample_series(
    series: pd.Series, frequency_seconds: int, interpolation_limit: int = 2
) -> pd.Series:
    if series.empty:
        return series
    freq = f"{frequency_seconds}s"
    resampled = series.resample(freq).mean()
    if interpolation_limit > 0:
        resampled = resampled.interpolate(
            method="linear", limit=interpolation_limit, limit_area="inside"
        )
    return resampled


def reindex_to_window(
    series: pd.Series, start: pd.Timestamp, end: pd.Timestamp, frequency_seconds: int
) -> pd.Series:
    """Reindex a series onto an explicit [start, end] grid at the given frequency."""
    freq = f"{frequency_seconds}s"
    full_index = pd.date_range(start=start, end=end, freq=freq, tz="UTC")
    return series.reindex(full_index)
