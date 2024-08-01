"""Prometheus HTTP API collector.

Responsibility
--------------
Fetch a set of named PromQL queries over a fixed time window using
Prometheus's ``/api/v1/query_range`` endpoint and turn the results into a
:class:`~perf_doctor.timeseries.model.MetricsDataset`.

Input model
-----------
- ``base_url``: Prometheus base URL (e.g. ``http://localhost:9090``)
- ``queries``: mapping of logical metric name -> PromQL expression
- ``start`` / ``end``: UTC datetimes bounding the window (normally derived
  from the load test's own time range)
- ``step_seconds``: Prometheus query resolution

Output model
------------
:class:`~perf_doctor.timeseries.model.MetricsDataset`, one
:class:`~perf_doctor.timeseries.model.TimeSeries` per logical metric name.

Algorithm
---------
1. For each ``(name, promql)`` pair, call ``query_range`` with retries
   (simple bounded exponential backoff on transient HTTP/network errors).
2. Prometheus can return more than one series for a query that isn't fully
   aggregated (e.g. distinct label sets). We sum same-timestamp values
   across series as a pragmatic default -- users are expected to write
   PromQL that already aggregates (``sum(...)``, ``avg(...)``); this is a
   safety net, not a substitute for a correct query.
3. Convert the resulting ``[timestamp, value]`` pairs into a ``TimeSeries``.

Limitations
-----------
- Synchronous, sequential requests (one per query). Fine for the handful of
  queries a typical project config declares; not built for hundreds of
  queries.
- No support for instant queries, only ``query_range``.
- Assumes Prometheus's default JSON API response shape; does not attempt to
  handle Thanos/Cortex/Mimir-specific extensions beyond what's
  API-compatible.
"""

from __future__ import annotations

import time
from collections import defaultdict
from datetime import UTC, datetime
from typing import Any

import httpx

from perf_doctor.ingestion.metrics.base import MetricsCollector, MetricsCollectorError
from perf_doctor.timeseries.model import MetricsDataset, TimeSeries, TimeSeriesPoint

_MAX_RETRIES = 3
_BACKOFF_BASE_SECONDS = 0.5


class PrometheusCollector(MetricsCollector):
    def __init__(
        self,
        base_url: str,
        step_seconds: int = 15,
        timeout_seconds: float = 30.0,
        client: httpx.Client | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.step_seconds = step_seconds
        self.timeout_seconds = timeout_seconds
        self._client = client or httpx.Client(timeout=timeout_seconds)

    def collect(
        self,
        queries: dict[str, str],
        start: datetime,
        end: datetime,
    ) -> MetricsDataset:
        metrics: dict[str, TimeSeries] = {}
        for name, promql in queries.items():
            metrics[name] = self._collect_one(name, promql, start, end)
        return MetricsDataset(metrics=metrics)

    def _collect_one(self, name: str, promql: str, start: datetime, end: datetime) -> TimeSeries:
        params: dict[str, str | float] = {
            "query": promql,
            "start": start.timestamp(),
            "end": end.timestamp(),
            "step": f"{self.step_seconds}s",
        }
        last_error: Exception | None = None
        for attempt in range(_MAX_RETRIES):
            try:
                response = self._client.get(f"{self.base_url}/api/v1/query_range", params=params)
                response.raise_for_status()
                payload = response.json()
                return self._to_time_series(name, promql, payload)
            except (httpx.HTTPError, ValueError) as exc:
                last_error = exc
                if attempt < _MAX_RETRIES - 1:
                    time.sleep(_BACKOFF_BASE_SECONDS * (2**attempt))
        raise MetricsCollectorError(
            f"Failed to fetch metric {name!r} ({promql!r}) from {self.base_url}: {last_error}"
        )

    def _to_time_series(self, name: str, promql: str, payload: dict[str, Any]) -> TimeSeries:
        if payload.get("status") != "success":
            raise MetricsCollectorError(
                f"Prometheus returned non-success status for {name!r}: {payload}"
            )
        result = payload.get("data", {}).get("result", [])
        if not result:
            return TimeSeries(
                name=name, unit="unknown", source="prometheus", labels={"promql": promql}
            )

        # Merge multiple label-series by summing same-timestamp values.
        merged: dict[float, float] = defaultdict(float)
        for series in result:
            for ts, val in series.get("values", []):
                try:
                    merged[float(ts)] += float(val)
                except ValueError:
                    continue  # Prometheus can return "NaN"/"+Inf" strings

        points = [
            TimeSeriesPoint(timestamp=datetime.fromtimestamp(ts, tz=UTC), value=v)
            for ts, v in sorted(merged.items())
        ]
        return TimeSeries(
            name=name,
            unit="unknown",
            source="prometheus",
            labels={"promql": promql},
            points=points,
        )

    def close(self) -> None:
        self._client.close()
