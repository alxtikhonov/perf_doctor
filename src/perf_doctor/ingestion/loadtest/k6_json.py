"""k6 JSON parser.

Responsibility
--------------
Parse k6's newline-delimited JSON metric stream (``k6 run --out
json=results.json``) into a
:class:`~perf_doctor.timeseries.model.WorkloadDataset`.

Input model
-----------
A file where each line is a JSON object of the form::

    {"type": "Point", "metric": "http_req_duration",
     "data": {"time": "2024-01-01T00:00:01.234Z", "value": 123.4, "tags": {...}}}

k6 emits raw per-request points, not pre-aggregated series, so unlike the
Locust parser this module has to bucket points itself before it can produce
a *time series* at all.

Output model
------------
:class:`~perf_doctor.timeseries.model.WorkloadDataset`, bucketed at
``bucket_seconds`` resolution (default 1s):

- ``throughput_rps``: count of ``http_reqs`` points per bucket / bucket width
- ``latency_ms``: p50/p90/p95/p99 of ``http_req_duration`` values per bucket
- ``error_rate``: mean of ``http_req_failed`` (0/1 rate metric) per bucket
- ``active_users``: last ``vus`` gauge value observed in each bucket

Algorithm
---------
1. Stream the file line by line (it can be large); parse each line as JSON,
   skip malformed lines rather than aborting the whole run.
2. Group points by metric name into flat lists of ``(timestamp, value)``.
3. Floor each timestamp to its bucket and aggregate per metric using the
   appropriate reducer (count-rate for counters, percentile for trends,
   mean for rates, last-value for gauges).
4. Build one aligned :class:`WorkloadDataset`.

Limitations
-----------
- Percentiles are computed independently per bucket from only the points
  that fall in that bucket; with a 1s bucket and low request rates this can
  be noisy. Downstream resampling can smooth this further.
- Only the four standard k6 HTTP metrics are consumed
  (``http_reqs``, ``http_req_duration``, ``http_req_failed``, ``vus``);
  custom metrics are ignored in v1.
- Assumes UTC or offset-aware ISO-8601 timestamps, which is what k6 emits.
"""

from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path

import numpy as np
import pandas as pd

from perf_doctor.ingestion.loadtest.base import LoadTestParseError, LoadTestParser
from perf_doctor.timeseries.model import TimeSeries, WorkloadDataset

_HTTP_REQS = "http_reqs"
_HTTP_REQ_DURATION = "http_req_duration"
_HTTP_REQ_FAILED = "http_req_failed"
_VUS = "vus"

_PERCENTILES = {"p50": 50, "p90": 90, "p95": 95, "p99": 99}


class K6JsonParser(LoadTestParser):
    format_name = "k6_json"

    def __init__(self, bucket_seconds: int = 1) -> None:
        if bucket_seconds <= 0:
            raise ValueError(
                f"bucket_seconds must be a positive integer, got {bucket_seconds!r}. "
                "A non-positive bucket width has no meaningful bucketing interval and "
                "previously crashed deep inside pandas with a cryptic ZeroDivisionError."
            )
        self.bucket_seconds = bucket_seconds

    def parse(self, path: str | Path) -> WorkloadDataset:
        p = Path(path)
        if not p.exists():
            raise LoadTestParseError(f"k6 JSON file not found: {p}")

        points_by_metric: dict[str, list[tuple[pd.Timestamp, float]]] = defaultdict(list)

        with p.open("r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    obj = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if obj.get("type") != "Point":
                    continue
                metric = obj.get("metric")
                data = obj.get("data", {})
                if metric not in (_HTTP_REQS, _HTTP_REQ_DURATION, _HTTP_REQ_FAILED, _VUS):
                    continue
                try:
                    ts = pd.Timestamp(data["time"]).tz_convert("UTC")
                    value = float(data["value"])
                except (KeyError, ValueError, TypeError):
                    continue
                points_by_metric[metric].append((ts, value))

        if not points_by_metric.get(_HTTP_REQS):
            raise LoadTestParseError(
                f"k6 JSON file {p} contains no '{_HTTP_REQS}' points; nothing to analyze."
            )

        bucket = f"{self.bucket_seconds}s"

        throughput = _bucket_count_rate(points_by_metric[_HTTP_REQS], bucket, self.bucket_seconds)
        error_rate = _bucket_mean(points_by_metric.get(_HTTP_REQ_FAILED, []), bucket)
        active_users = _bucket_last(points_by_metric.get(_VUS, []), bucket)

        latency_ms: dict[str, TimeSeries] = {}
        duration_points = points_by_metric.get(_HTTP_REQ_DURATION, [])
        for label, pct in _PERCENTILES.items():
            series = _bucket_percentile(duration_points, bucket, pct)
            if not series.empty:
                latency_ms[label] = TimeSeries.from_pandas(
                    series, name=f"latency_{label}", unit="ms", source="load_test"
                )

        return WorkloadDataset(
            source_format="k6_json",
            throughput_rps=TimeSeries.from_pandas(
                throughput, name="throughput_rps", unit="rps", source="load_test"
            ),
            latency_ms=latency_ms,
            error_rate=TimeSeries.from_pandas(
                error_rate, name="error_rate", unit="ratio", source="load_test"
            ),
            active_users=(
                TimeSeries.from_pandas(
                    active_users, name="active_users", unit="count", source="load_test"
                )
                if not active_users.empty
                else None
            ),
        )


def _to_series(points: list[tuple[pd.Timestamp, float]]) -> pd.Series:
    if not points:
        return pd.Series(dtype="float64")
    idx = pd.DatetimeIndex([t for t, _ in points])
    return pd.Series([v for _, v in points], index=idx).sort_index()


def _bucket_count_rate(
    points: list[tuple[pd.Timestamp, float]], bucket: str, bucket_seconds: int
) -> pd.Series:
    s = _to_series(points)
    if s.empty:
        return s
    counts = s.resample(bucket).count()
    return counts.astype(float) / bucket_seconds


def _bucket_mean(points: list[tuple[pd.Timestamp, float]], bucket: str) -> pd.Series:
    s = _to_series(points)
    if s.empty:
        return s
    return s.resample(bucket).mean()


def _bucket_last(points: list[tuple[pd.Timestamp, float]], bucket: str) -> pd.Series:
    s = _to_series(points)
    if s.empty:
        return s
    return s.resample(bucket).last().ffill()


def _bucket_percentile(
    points: list[tuple[pd.Timestamp, float]], bucket: str, pct: int
) -> pd.Series:
    s = _to_series(points)
    if s.empty:
        return s
    return (
        s.resample(bucket)
        .apply(lambda x: float(np.percentile(x, pct)) if len(x) else np.nan)
        .dropna()
    )
