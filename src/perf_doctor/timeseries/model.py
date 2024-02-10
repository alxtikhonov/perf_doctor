"""Common internal time-series model.

Responsibility
--------------
Provide a single, source-agnostic representation of a time series that every
ingestion parser (Locust CSV, k6 JSON, Prometheus) converts into, and that
every downstream module (normalization, analysis, evidence, diagnosis)
consumes. Nothing outside ``perf_doctor.ingestion`` should ever look at a raw
CSV row or a raw Prometheus JSON blob again after this boundary.

Input model
-----------
Ingestion parsers produce lists of ``(timestamp, value)`` pairs, generally
already aggregated (e.g. one row per reporting interval for Locust, one
sample per scrape interval for Prometheus).

Output model
------------
:class:`TimeSeries` -- a named, unit-tagged, labeled sequence of
:class:`TimeSeriesPoint`. :class:`TimeSeriesCollection` groups related series
(e.g. all latency percentiles). :class:`WorkloadDataset` and
:class:`MetricsDataset` are the two top-level bundles that flow through the
rest of the pipeline.

Algorithm
---------
This module is intentionally "dumb": it does not resample, interpolate, or
otherwise transform data. Its only real logic is timezone normalization
(everything is coerced to UTC) and conversion to/from ``pandas.Series`` for
numeric work.

Limitations
-----------
- Values are always ``float``; counters, gauges, and histograms are expected
  to already be converted to plain numbers by the collector (e.g. a
  histogram quantile query resolves to a single float series).
- No unit conversion is performed here; ``unit`` is metadata for humans and
  for the evidence layer, not something this module enforces.
- Irregular sampling intervals are allowed at this layer; resampling to a
  regular grid happens explicitly in ``perf_doctor.timeseries.resampling``.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal

import pandas as pd
from pydantic import BaseModel, Field, field_validator

SourceKind = Literal["load_test", "prometheus", "derived"]


class TimeSeriesPoint(BaseModel):
    """A single (timestamp, value) observation."""

    timestamp: datetime
    value: float

    @field_validator("timestamp")
    @classmethod
    def _to_utc(cls, v: datetime) -> datetime:
        if v.tzinfo is None:
            return v.replace(tzinfo=timezone.utc)
        return v.astimezone(timezone.utc)


class TimeSeries(BaseModel):
    """A named, unit-tagged sequence of observations from a single source."""

    name: str
    unit: str
    source: SourceKind
    labels: dict[str, str] = Field(default_factory=dict)
    points: list[TimeSeriesPoint] = Field(default_factory=list)

    @property
    def is_empty(self) -> bool:
        return len(self.points) == 0

    @property
    def start(self) -> datetime | None:
        return self.points[0].timestamp if self.points else None

    @property
    def end(self) -> datetime | None:
        return self.points[-1].timestamp if self.points else None

    def __len__(self) -> int:
        return len(self.points)

    def to_pandas(self) -> pd.Series:
        """Convert to a ``pandas.Series`` indexed by UTC timestamp, sorted."""
        if self.is_empty:
            return pd.Series(dtype="float64", name=self.name)
        idx = pd.DatetimeIndex([p.timestamp for p in self.points], name="timestamp")
        series = pd.Series([p.value for p in self.points], index=idx, name=self.name)
        return series.sort_index()

    @classmethod
    def from_pandas(
        cls,
        series: pd.Series,
        *,
        name: str,
        unit: str,
        source: SourceKind,
        labels: dict[str, str] | None = None,
    ) -> TimeSeries:
        """Build a :class:`TimeSeries` from a ``pandas.Series`` indexed by time."""
        clean = series.dropna()
        points = [
            TimeSeriesPoint(timestamp=ts.to_pydatetime(), value=float(v))
            for ts, v in clean.items()
        ]
        return cls(name=name, unit=unit, source=source, labels=labels or {}, points=points)


class TimeSeriesCollection(BaseModel):
    """A named group of related time series (e.g. latency percentiles)."""

    series: dict[str, TimeSeries] = Field(default_factory=dict)

    def __getitem__(self, key: str) -> TimeSeries:
        return self.series[key]

    def __contains__(self, key: object) -> bool:
        return key in self.series

    def names(self) -> list[str]:
        return list(self.series.keys())

    def to_frame(self) -> pd.DataFrame:
        return pd.DataFrame({name: ts.to_pandas() for name, ts in self.series.items()})


class WorkloadDataset(BaseModel):
    """Normalized load-test output.

    ``latency_ms`` maps a percentile label (``"p50"``, ``"p95"``, ...) to its
    series. ``active_users`` is optional because not all load generators
    report concurrency directly.
    """

    source_format: Literal["locust_csv", "k6_json"]
    throughput_rps: TimeSeries
    latency_ms: dict[str, TimeSeries] = Field(default_factory=dict)
    error_rate: TimeSeries
    active_users: TimeSeries | None = None

    def to_frame(self) -> pd.DataFrame:
        cols: dict[str, pd.Series] = {"throughput_rps": self.throughput_rps.to_pandas()}
        for pct, ts in sorted(self.latency_ms.items()):
            cols[f"latency_{pct}_ms"] = ts.to_pandas()
        cols["error_rate"] = self.error_rate.to_pandas()
        if self.active_users is not None:
            cols["active_users"] = self.active_users.to_pandas()
        return pd.DataFrame(cols)


class MetricsDataset(BaseModel):
    """Normalized infrastructure/application metrics, keyed by logical name.

    The key (e.g. ``"db_pool_active_connections"``) is the *logical* metric
    name used throughout the config and rules, independent of the exact
    Prometheus query that produced it.
    """

    metrics: dict[str, TimeSeries] = Field(default_factory=dict)

    def __contains__(self, key: object) -> bool:
        return key in self.metrics

    def __getitem__(self, key: str) -> TimeSeries:
        return self.metrics[key]

    def get(self, key: str) -> TimeSeries | None:
        return self.metrics.get(key)

    def names(self) -> list[str]:
        return list(self.metrics.keys())

    def to_frame(self) -> pd.DataFrame:
        return pd.DataFrame({name: ts.to_pandas() for name, ts in self.metrics.items()})
