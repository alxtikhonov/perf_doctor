"""Synthetic scenario generators.

Responsibility
--------------
Produce five deterministic scenarios, each modeling a distinct real-world
performance investigation:

1. ``db_pool_exhaustion`` -- a connection pool becomes the limiting factor.
2. ``cpu_saturation`` -- the application service is compute-bound.
3. ``kafka_consumer_saturation`` -- consumer-side processing can't keep up
   with the incoming message rate.
4. ``slow_downstream_dependency`` -- a downstream HTTP dependency is slow,
   and the primary service is blocked waiting on it.
5. ``inconclusive`` -- throughput scales cleanly across the whole tested
   range; there is no bottleneck to find, and the tool should say so
   rather than manufacture one.

Input model
-----------
A seed (for reproducibility) and a point count (test duration proxy).

Output model
------------
:class:`SyntheticScenario`, bundling a
:class:`~perf_doctor.timeseries.model.WorkloadDataset`, a
:class:`~perf_doctor.timeseries.model.MetricsDataset`, and a matching
:class:`~perf_doctor.config.models.ArchitectureContext` that declares every
component referenced by the metrics (including capacities, where that
matters for saturation detection).

Algorithm
---------
Each scenario builds a ramping ``active_users`` load axis, then derives
throughput, latency and metric curves from it using simple closed-form
shapes (piecewise-linear regimes, not physical queueing simulations) chosen
specifically to trigger the corresponding detector at realistic load
levels. A small amount of seeded Gaussian noise is added throughout so the
data isn't suspiciously smooth, without ever being large enough to erase
the intended signature.

Limitations
-----------
These are illustrative caricatures of real bottleneck signatures, not
outputs of an actual queueing simulation -- they are tuned to reliably
trigger perf-doctor's own detectors at their default thresholds, which is
what makes them useful as regression fixtures. They should not be read as
realistic magnitudes for any particular real system.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime

import numpy as np
import pandas as pd

from perf_doctor.config.models import ArchitectureComponent, ArchitectureContext
from perf_doctor.timeseries.model import MetricsDataset, SourceKind, TimeSeries, WorkloadDataset

_START = datetime(2024, 1, 1, tzinfo=UTC)


@dataclass
class SyntheticScenario:
    name: str
    description: str
    workload: WorkloadDataset
    metrics: MetricsDataset
    architecture: ArchitectureContext


def _index(n: int, step_seconds: int = 10, start: datetime = _START) -> pd.DatetimeIndex:
    return pd.date_range(start=start, periods=n, freq=f"{step_seconds}s", tz="UTC")


def _ts(
    idx: pd.DatetimeIndex, values: np.ndarray, name: str, unit: str, source: SourceKind
) -> TimeSeries:
    series = pd.Series(values, index=idx, name=name)
    return TimeSeries.from_pandas(series, name=name, unit=unit, source=source)


def _ramp(n: int, low: float, high: float) -> np.ndarray:
    return np.linspace(low, high, n)


def generate_db_pool_exhaustion(seed: int = 1001, n_points: int = 90) -> SyntheticScenario:
    rng = np.random.default_rng(seed)
    idx = _index(n_points)
    load = _ramp(n_points, 5, 220)

    pool_capacity = 50.0
    throughput = np.where(load < 130, load * 0.85, 110 + (load - 130) * 0.03)
    throughput += rng.normal(0, 1.5, n_points)

    latency = np.where(load < 130, 35 + load * 0.15, 35 + 130 * 0.15 + (load - 130) * 1.8)
    latency += rng.normal(0, 2.0, n_points)

    pool_active = pool_capacity * (1 - 0.9 * np.exp(-load / 40))
    pool_active += rng.normal(0, 0.5, n_points)
    pool_active = np.clip(pool_active, 0, pool_capacity)

    pool_wait_ms = np.where(load < 130, 1.0 + rng.normal(0, 0.3, n_points).clip(min=-0.5), 0.0)
    pool_wait_ms = np.where(
        load >= 130, 2.0 + (load - 130) * 0.9 + rng.normal(0, 3, n_points), pool_wait_ms
    )
    pool_wait_ms = np.clip(pool_wait_ms, 0, None)

    cpu_util = 0.15 + load / load.max() * 0.35 + rng.normal(0, 0.02, n_points)
    cpu_util = np.clip(cpu_util, 0.05, 0.7)

    error_rate = np.where(load < 160, 0.0, (load - 160) * 0.0003)
    error_rate = np.clip(error_rate + rng.normal(0, 0.0005, n_points), 0, None)

    workload = WorkloadDataset(
        source_format="locust_csv",
        throughput_rps=_ts(idx, throughput, "throughput_rps", "rps", "load_test"),
        latency_ms={"p95": _ts(idx, latency, "latency_p95", "ms", "load_test")},
        error_rate=_ts(idx, error_rate, "error_rate", "ratio", "load_test"),
        active_users=_ts(idx, load, "active_users", "count", "load_test"),
    )
    metrics = MetricsDataset(
        metrics={
            "db_pool_active_connections": _ts(
                idx, pool_active, "db_pool_active_connections", "count", "prometheus"
            ),
            "db_pool_wait_time_ms": _ts(
                idx, pool_wait_ms, "db_pool_wait_time_ms", "ms", "prometheus"
            ),
            "cpu_utilization": _ts(idx, cpu_util, "cpu_utilization", "ratio", "prometheus"),
        }
    )
    architecture = ArchitectureContext(
        components=[
            ArchitectureComponent(
                name="db_pool",
                kind="connection_pool",
                depends_on=["postgres"],
                metrics=["db_pool_active_connections", "db_pool_wait_time_ms"],
                metric_capacities={"db_pool_active_connections": pool_capacity},
            ),
            ArchitectureComponent(
                name="checkout_service",
                kind="application",
                metrics=["cpu_utilization"],
            ),
        ]
    )
    return SyntheticScenario(
        name="db_pool_exhaustion",
        description="Database connection pool exhaustion limits throughput under load.",
        workload=workload,
        metrics=metrics,
        architecture=architecture,
    )


def generate_cpu_saturation(seed: int = 1002, n_points: int = 90) -> SyntheticScenario:
    rng = np.random.default_rng(seed)
    idx = _index(n_points)
    load = _ramp(n_points, 5, 220)

    throughput = np.where(load < 140, load * 0.8, 112 + (load - 140) * 0.02)
    throughput += rng.normal(0, 1.5, n_points)

    latency = np.where(load < 140, 30 + load * 0.12, 30 + 140 * 0.12 + (load - 140) * 1.6)
    latency += rng.normal(0, 2.0, n_points)

    cpu_util = 0.95 - 0.7 * np.exp(-load / 35)
    cpu_util += rng.normal(0, 0.01, n_points)
    cpu_util = np.clip(cpu_util, 0.1, 0.99)

    pool_active = 5 + load * 0.05 + rng.normal(0, 0.5, n_points)
    pool_active = np.clip(pool_active, 0, 50)

    error_rate = np.clip(rng.normal(0, 0.0003, n_points), 0, None)

    workload = WorkloadDataset(
        source_format="locust_csv",
        throughput_rps=_ts(idx, throughput, "throughput_rps", "rps", "load_test"),
        latency_ms={"p95": _ts(idx, latency, "latency_p95", "ms", "load_test")},
        error_rate=_ts(idx, error_rate, "error_rate", "ratio", "load_test"),
        active_users=_ts(idx, load, "active_users", "count", "load_test"),
    )
    metrics = MetricsDataset(
        metrics={
            "cpu_utilization": _ts(idx, cpu_util, "cpu_utilization", "ratio", "prometheus"),
            "db_pool_active_connections": _ts(
                idx, pool_active, "db_pool_active_connections", "count", "prometheus"
            ),
        }
    )
    architecture = ArchitectureContext(
        components=[
            ArchitectureComponent(
                name="checkout_service",
                kind="application",
                metrics=["cpu_utilization"],
            ),
            ArchitectureComponent(
                name="db_pool",
                kind="connection_pool",
                metrics=["db_pool_active_connections"],
                metric_capacities={"db_pool_active_connections": 50},
            ),
        ]
    )
    return SyntheticScenario(
        name="cpu_saturation",
        description="The application service is CPU-bound under load.",
        workload=workload,
        metrics=metrics,
        architecture=architecture,
    )


def generate_kafka_consumer_saturation(seed: int = 1003, n_points: int = 90) -> SyntheticScenario:
    rng = np.random.default_rng(seed)
    idx = _index(n_points)
    load = _ramp(n_points, 5, 220)

    throughput = np.where(load < 110, load * 0.9, 99 + (load - 110) * 0.015)
    throughput += rng.normal(0, 1.5, n_points)

    latency = np.where(load < 110, 25 + load * 0.1, 25 + 110 * 0.1 + (load - 110) * 1.1)
    latency += rng.normal(0, 2.5, n_points)

    consumer_lag = np.where(
        load < 110, load * 0.3, load * 0.3 + np.clip(load - 110, 0, None) ** 1.6 * 0.5
    )
    consumer_lag = np.clip(consumer_lag + rng.normal(0, 5, n_points), 0, None)

    api_cpu = 0.2 + load / load.max() * 0.25 + rng.normal(0, 0.02, n_points)
    api_cpu = np.clip(api_cpu, 0.05, 0.6)

    error_rate = np.clip(rng.normal(0, 0.0004, n_points), 0, None)

    workload = WorkloadDataset(
        source_format="locust_csv",
        throughput_rps=_ts(idx, throughput, "throughput_rps", "rps", "load_test"),
        latency_ms={"p95": _ts(idx, latency, "latency_p95", "ms", "load_test")},
        error_rate=_ts(idx, error_rate, "error_rate", "ratio", "load_test"),
        active_users=_ts(idx, load, "active_users", "count", "load_test"),
    )
    metrics = MetricsDataset(
        metrics={
            "kafka_consumer_lag": _ts(
                idx, consumer_lag, "kafka_consumer_lag", "count", "prometheus"
            ),
            "cpu_utilization": _ts(idx, api_cpu, "cpu_utilization", "ratio", "prometheus"),
        }
    )
    architecture = ArchitectureContext(
        components=[
            ArchitectureComponent(
                name="order_events_consumer",
                kind="queue_consumer",
                depends_on=["kafka"],
                metrics=["kafka_consumer_lag"],
            ),
            ArchitectureComponent(
                name="ingest_api",
                kind="application",
                metrics=["cpu_utilization"],
            ),
        ]
    )
    return SyntheticScenario(
        name="kafka_consumer_saturation",
        description="Kafka consumer group cannot keep up with the incoming message rate.",
        workload=workload,
        metrics=metrics,
        architecture=architecture,
    )


def generate_slow_downstream_dependency(seed: int = 1004, n_points: int = 90) -> SyntheticScenario:
    rng = np.random.default_rng(seed)
    idx = _index(n_points)
    load = _ramp(n_points, 5, 220)

    throughput = np.where(load < 120, load * 0.82, 98 + (load - 120) * 0.02)
    throughput += rng.normal(0, 1.5, n_points)

    downstream_wait = np.where(load < 120, 20 + rng.normal(0, 2, n_points), 20 + (load - 120) * 2.2)
    downstream_wait = np.clip(downstream_wait + rng.normal(0, 3, n_points), 5, None)

    latency = 40 + downstream_wait * 1.1 + rng.normal(0, 2.0, n_points)

    cpu_util = 0.15 + load / load.max() * 0.2 + rng.normal(0, 0.02, n_points)
    cpu_util = np.clip(cpu_util, 0.05, 0.55)

    pool_active = 4 + load * 0.04 + rng.normal(0, 0.5, n_points)
    pool_active = np.clip(pool_active, 0, 50)

    error_rate = np.where(load < 170, 0.0, (load - 170) * 0.0002)
    error_rate = np.clip(error_rate + rng.normal(0, 0.0003, n_points), 0, None)

    workload = WorkloadDataset(
        source_format="locust_csv",
        throughput_rps=_ts(idx, throughput, "throughput_rps", "rps", "load_test"),
        latency_ms={"p95": _ts(idx, latency, "latency_p95", "ms", "load_test")},
        error_rate=_ts(idx, error_rate, "error_rate", "ratio", "load_test"),
        active_users=_ts(idx, load, "active_users", "count", "load_test"),
    )
    metrics = MetricsDataset(
        metrics={
            "payments_api_wait_time_ms": _ts(
                idx, downstream_wait, "payments_api_wait_time_ms", "ms", "prometheus"
            ),
            "cpu_utilization": _ts(idx, cpu_util, "cpu_utilization", "ratio", "prometheus"),
            "db_pool_active_connections": _ts(
                idx, pool_active, "db_pool_active_connections", "count", "prometheus"
            ),
        }
    )
    architecture = ArchitectureContext(
        components=[
            ArchitectureComponent(
                name="payments_api",
                kind="downstream_dependency",
                metrics=["payments_api_wait_time_ms"],
            ),
            ArchitectureComponent(
                name="checkout_service",
                kind="application",
                metrics=["cpu_utilization"],
            ),
            ArchitectureComponent(
                name="db_pool",
                kind="connection_pool",
                metrics=["db_pool_active_connections"],
                metric_capacities={"db_pool_active_connections": 50},
            ),
        ]
    )
    return SyntheticScenario(
        name="slow_downstream_dependency",
        description=(
            "A downstream payments dependency slows down under load and blocks the "
            "checkout service."
        ),
        workload=workload,
        metrics=metrics,
        architecture=architecture,
    )


def generate_inconclusive(seed: int = 1005, n_points: int = 90) -> SyntheticScenario:
    rng = np.random.default_rng(seed)
    idx = _index(n_points)
    load = _ramp(n_points, 5, 220)

    throughput = load * 0.9 + rng.normal(0, 2.0, n_points)
    latency = 30 + rng.normal(0, 2.5, n_points)  # flat, noisy, no relation to load
    cpu_util = 0.2 + rng.normal(0, 0.03, n_points)
    cpu_util = np.clip(cpu_util, 0.1, 0.4)
    pool_active = 8 + rng.normal(0, 1.0, n_points)
    pool_active = np.clip(pool_active, 0, 50)
    error_rate = np.clip(rng.normal(0, 0.0002, n_points), 0, None)

    workload = WorkloadDataset(
        source_format="locust_csv",
        throughput_rps=_ts(idx, throughput, "throughput_rps", "rps", "load_test"),
        latency_ms={"p95": _ts(idx, latency, "latency_p95", "ms", "load_test")},
        error_rate=_ts(idx, error_rate, "error_rate", "ratio", "load_test"),
        active_users=_ts(idx, load, "active_users", "count", "load_test"),
    )
    metrics = MetricsDataset(
        metrics={
            "cpu_utilization": _ts(idx, cpu_util, "cpu_utilization", "ratio", "prometheus"),
            "db_pool_active_connections": _ts(
                idx, pool_active, "db_pool_active_connections", "count", "prometheus"
            ),
        }
    )
    architecture = ArchitectureContext(
        components=[
            ArchitectureComponent(
                name="checkout_service", kind="application", metrics=["cpu_utilization"]
            ),
            ArchitectureComponent(
                name="db_pool",
                kind="connection_pool",
                metrics=["db_pool_active_connections"],
                metric_capacities={"db_pool_active_connections": 50},
            ),
        ]
    )
    return SyntheticScenario(
        name="inconclusive",
        description=(
            "Throughput scales cleanly across the tested range; no bottleneck signature present."
        ),
        workload=workload,
        metrics=metrics,
        architecture=architecture,
    )


SCENARIOS = {
    "db_pool_exhaustion": generate_db_pool_exhaustion,
    "cpu_saturation": generate_cpu_saturation,
    "kafka_consumer_saturation": generate_kafka_consumer_saturation,
    "slow_downstream_dependency": generate_slow_downstream_dependency,
    "inconclusive": generate_inconclusive,
}
