"""Timestamp normalization and resampling orchestration.

Responsibility
--------------
Take a :class:`~perf_doctor.timeseries.model.WorkloadDataset` and an
optional :class:`~perf_doctor.timeseries.model.MetricsDataset`, and produce
a single time-aligned :class:`~perf_doctor.timeseries.normalized.NormalizedDataset`
that the analysis engine can operate on column-by-column without worrying
about differing sample rates or clock offsets.

Input model
-----------
``WorkloadDataset`` (required) and ``MetricsDataset`` (optional -- a project
can be analyzed with load-test data alone, though most bottleneck hypotheses
need infra metrics as corroborating evidence).

Output model
------------
:class:`~perf_doctor.timeseries.normalized.NormalizedDataset`.

Algorithm
---------
1. Compute the workload's own time window (its first and last data point).
2. If metrics are present, intersect that window with the metrics' window --
   analysis should never extend into a region where only one side has data,
   since that produces one-sided "signals" that are really just missing
   data.
3. Resample every workload and metric series independently onto a shared
   regular grid at ``frequency_seconds`` resolution, using
   :mod:`perf_doctor.timeseries.resampling`.
4. Assemble the two resulting frames into a ``NormalizedDataset``.

Limitations
-----------
- If the workload and metrics windows do not overlap at all, this raises
  rather than silently returning an empty dataset -- an empty analysis that
  looks like "no signals found" is worse than a clear error.
- Clock skew between the load generator and Prometheus is not detected or
  corrected; both are assumed to be reasonably NTP-synced, which is true for
  most CI/staging environments this tool targets.
"""

from __future__ import annotations

from datetime import datetime

import pandas as pd

from perf_doctor.timeseries.model import MetricsDataset, WorkloadDataset
from perf_doctor.timeseries.normalized import NormalizedDataset
from perf_doctor.timeseries.resampling import reindex_to_window, resample_series


class NormalizationError(Exception):
    """Raised when workload and metrics data cannot be time-aligned."""


def normalize(
    workload: WorkloadDataset,
    metrics: MetricsDataset | None,
    frequency_seconds: int = 15,
    interpolation_limit: int = 2,
) -> NormalizedDataset:
    workload_frame = workload.to_frame()
    if workload_frame.empty or workload_frame.index.empty:
        raise NormalizationError("Workload dataset has no data points to normalize.")

    w_start, w_end = workload_frame.index.min(), workload_frame.index.max()

    if metrics is not None and metrics.metrics:
        metrics_frame = metrics.to_frame()
        non_empty_cols = [c for c in metrics_frame.columns if metrics_frame[c].notna().any()]
        metrics_frame = metrics_frame[non_empty_cols]
    else:
        metrics_frame = pd.DataFrame()

    if not metrics_frame.empty:
        m_start, m_end = metrics_frame.index.min(), metrics_frame.index.max()
        start = max(w_start, m_start)
        end = min(w_end, m_end)
        if start >= end:
            raise NormalizationError(
                "Workload and metrics time windows do not overlap: "
                f"workload=[{w_start}, {w_end}] metrics=[{m_start}, {m_end}]"
            )
    else:
        start, end = w_start, w_end

    norm_workload = _resample_frame(workload_frame, start, end, frequency_seconds, interpolation_limit)
    norm_metrics = _resample_frame(metrics_frame, start, end, frequency_seconds, interpolation_limit)

    return NormalizedDataset(
        frequency_seconds=frequency_seconds,
        start=start.to_pydatetime(),
        end=end.to_pydatetime(),
        workload=norm_workload,
        metrics=norm_metrics,
    )


def _resample_frame(
    frame: pd.DataFrame,
    start: pd.Timestamp,
    end: pd.Timestamp,
    frequency_seconds: int,
    interpolation_limit: int,
) -> pd.DataFrame:
    if frame.empty:
        return frame
    out = {}
    for col in frame.columns:
        resampled = resample_series(frame[col], frequency_seconds, interpolation_limit)
        out[col] = reindex_to_window(resampled, start, end, frequency_seconds)
    return pd.DataFrame(out)
