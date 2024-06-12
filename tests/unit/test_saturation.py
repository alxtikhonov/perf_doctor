from __future__ import annotations

import numpy as np
import pandas as pd

from perf_doctor.analysis.saturation import detect_saturation
from perf_doctor.config.models import SaturationThresholds


def _idx(n=40):
    return pd.date_range("2024-01-01", periods=n, freq="10s", tz="UTC")


def test_sustained_high_utilization_is_saturated() -> None:
    idx = _idx()
    values = np.concatenate([np.linspace(0.2, 0.85, 15), np.full(25, 0.95)])
    series = pd.Series(values, index=idx)
    signal = detect_saturation(series, SaturationThresholds(), metric="cpu_utilization")
    assert signal.detected is True
    assert signal.saturation_start is not None
    assert signal.saturated_fraction > 0.5


def test_brief_spike_is_not_saturation() -> None:
    idx = _idx()
    values = np.full(40, 0.3)
    values[20] = 0.99
    series = pd.Series(values, index=idx)
    signal = detect_saturation(series, SaturationThresholds(), metric="cpu_utilization")
    assert signal.detected is False


def test_capacity_normalizes_raw_counts() -> None:
    idx = _idx()
    # 50-connection pool, sustained near its cap
    values = np.concatenate([np.linspace(5, 45, 10), np.full(30, 48)])
    series = pd.Series(values, index=idx)
    signal = detect_saturation(
        series, SaturationThresholds(), metric="db_pool_active_connections", capacity=50.0
    )
    assert signal.detected is True
    assert signal.peak_ratio is not None
    assert signal.peak_ratio > 0.9


def test_empty_series_handled() -> None:
    series = pd.Series(dtype="float64")
    signal = detect_saturation(series, SaturationThresholds(), metric="cpu_utilization")
    assert signal.detected is False
    assert signal.note == "no_data"


def test_per_metric_threshold_override() -> None:
    idx = _idx()
    values = np.full(40, 0.55)
    series = pd.Series(values, index=idx)
    thresholds = SaturationThresholds(per_metric_threshold={"custom_metric": 0.5})
    signal = detect_saturation(series, thresholds, metric="custom_metric")
    assert signal.detected is True
