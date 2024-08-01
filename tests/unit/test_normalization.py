from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from perf_doctor.timeseries.model import (
    MetricsDataset,
    TimeSeries,
    TimeSeriesPoint,
    WorkloadDataset,
)
from perf_doctor.timeseries.normalization import NormalizationError, normalize


def _ts(
    name: str, start: datetime, n: int, step_seconds: int, value_fn, source="load_test"
) -> TimeSeries:
    points = [
        TimeSeriesPoint(timestamp=start + timedelta(seconds=i * step_seconds), value=value_fn(i))
        for i in range(n)
    ]
    return TimeSeries(name=name, unit="unit", source=source, points=points)


def _workload(start: datetime) -> WorkloadDataset:
    return WorkloadDataset(
        source_format="locust_csv",
        throughput_rps=_ts("throughput_rps", start, 20, 5, lambda i: float(i)),
        latency_ms={"p95": _ts("latency_p95", start, 20, 5, lambda i: 100 + i)},
        error_rate=_ts("error_rate", start, 20, 5, lambda i: 0.0),
        active_users=_ts("active_users", start, 20, 5, lambda i: 10.0),
    )


def test_normalize_aligns_workload_and_metrics() -> None:
    start = datetime(2024, 1, 1, tzinfo=timezone.utc)
    workload = _workload(start)
    metrics = MetricsDataset(
        metrics={
            "cpu": _ts(
                "cpu", start + timedelta(seconds=10), 15, 5, lambda i: 0.5, source="prometheus"
            )
        }
    )

    result = normalize(workload, metrics, frequency_seconds=5, interpolation_limit=1)

    assert result.start >= start
    assert "cpu" in result.metrics.columns
    assert "throughput_rps" in result.workload.columns
    assert len(result.workload) == len(result.metrics)


def test_normalize_without_metrics() -> None:
    start = datetime(2024, 1, 1, tzinfo=timezone.utc)
    workload = _workload(start)
    result = normalize(workload, None, frequency_seconds=5)
    assert result.metrics.empty
    assert not result.workload.empty


def test_normalize_raises_on_non_overlapping_windows() -> None:
    start = datetime(2024, 1, 1, tzinfo=timezone.utc)
    workload = _workload(start)
    far_future = start + timedelta(days=30)
    metrics = MetricsDataset(
        metrics={"cpu": _ts("cpu", far_future, 5, 5, lambda i: 0.5, source="prometheus")}
    )
    with pytest.raises(NormalizationError):
        normalize(workload, metrics, frequency_seconds=5)


def test_normalize_empty_workload_raises() -> None:
    empty_ts = TimeSeries(name="x", unit="u", source="load_test", points=[])
    workload = WorkloadDataset(
        source_format="locust_csv",
        throughput_rps=empty_ts,
        latency_ms={},
        error_rate=empty_ts,
    )
    with pytest.raises(NormalizationError):
        normalize(workload, None, frequency_seconds=5)
