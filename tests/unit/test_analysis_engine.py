from __future__ import annotations

import numpy as np
import pandas as pd

from perf_doctor.analysis.engine import run_analysis
from perf_doctor.config.models import (
    AppConfig,
    ArchitectureComponent,
    ArchitectureContext,
    LoadTestSourceConfig,
)
from perf_doctor.timeseries.normalized import NormalizedDataset


def _make_dataset(n=60) -> NormalizedDataset:
    idx = pd.date_range("2024-01-01", periods=n, freq="10s", tz="UTC")
    load = np.linspace(5, 200, n)
    throughput = np.where(load < 100, load * 0.9, 90 + (load - 100) * 0.02)
    latency = np.where(load < 100, 40 + load * 0.1, 40 + 100 * 0.1 + (load - 100) * 1.5)
    ramp_len = n // 3
    db_conns = np.concatenate([np.linspace(5, 45, ramp_len), np.full(n - ramp_len, 49)])

    workload = pd.DataFrame(
        {
            "throughput_rps": throughput,
            "latency_p95_ms": latency,
            "error_rate": np.zeros(n),
            "active_users": load,
        },
        index=idx,
    )
    metrics = pd.DataFrame({"db_pool_active_connections": db_conns}, index=idx)

    return NormalizedDataset(
        frequency_seconds=10,
        start=idx[0].to_pydatetime(),
        end=idx[-1].to_pydatetime(),
        workload=workload,
        metrics=metrics,
    )


def _make_config() -> AppConfig:
    return AppConfig(
        project_name="test",
        load_test=LoadTestSourceConfig(format="locust_csv", path="x.csv"),
        architecture=ArchitectureContext(
            components=[
                ArchitectureComponent(
                    name="db_pool",
                    kind="connection_pool",
                    metrics=["db_pool_active_connections"],
                    metric_capacities={"db_pool_active_connections": 50},
                )
            ]
        ),
    )


def test_run_analysis_produces_all_signal_types() -> None:
    dataset = _make_dataset()
    config = _make_config()
    result = run_analysis(dataset, config)

    assert result.load_level_source == "active_users"
    assert len(result.plateau_signals) == 1
    assert len(result.inflection_signals) == 1
    assert len(result.saturation_signals) == 1
    assert len(result.trend_signals) >= 1
    assert len(result.correlation_signals) == 1

    assert result.plateau_signals[0].detected is True
    assert result.saturation_signals[0].detected is True
    # capacity-aware: 49/50 connections is clearly saturated
    assert result.saturation_signals[0].peak_ratio > 0.9


def test_falls_back_to_elapsed_time_without_active_users() -> None:
    dataset = _make_dataset()
    dataset.workload = dataset.workload.drop(columns=["active_users"])
    config = _make_config()
    result = run_analysis(dataset, config)
    assert result.load_level_source == "elapsed_time"


def test_run_analysis_with_no_metrics_at_all() -> None:
    """A project with no Prometheus config at all should still get a full
    workload-side analysis (plateau/inflection), just no saturation/trend/
    correlation signals."""
    dataset = _make_dataset()
    dataset.metrics = dataset.metrics.iloc[0:0].drop(columns=dataset.metrics.columns)
    config = _make_config()
    result = run_analysis(dataset, config)
    assert len(result.plateau_signals) == 1
    assert result.saturation_signals == []
    assert result.correlation_signals == []
