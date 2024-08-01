from __future__ import annotations

import numpy as np
import pandas as pd

from perf_doctor.analysis.trend import detect_trend
from perf_doctor.config.models import TrendThresholds


def _idx(n=40):
    return pd.date_range("2024-01-01", periods=n, freq="10s", tz="UTC")


def test_detects_growing_trend() -> None:
    idx = _idx()
    rng = np.random.default_rng(3)
    values = np.linspace(10, 500, len(idx)) + rng.normal(0, 5, len(idx))
    signal = detect_trend(
        pd.Series(values, index=idx), TrendThresholds(), metric="kafka_consumer_lag"
    )
    assert signal.detected is True
    assert signal.direction == "increasing"
    assert signal.confidence > 0.5


def test_detects_decreasing_trend() -> None:
    idx = _idx()
    values = np.linspace(500, 10, len(idx))
    signal = detect_trend(pd.Series(values, index=idx), TrendThresholds(), metric="queue_depth")
    assert signal.detected is True
    assert signal.direction == "decreasing"


def test_flat_noisy_series_has_no_trend() -> None:
    idx = _idx()
    rng = np.random.default_rng(4)
    values = 100 + rng.normal(0, 3, len(idx))
    signal = detect_trend(pd.Series(values, index=idx), TrendThresholds(), metric="queue_depth")
    assert signal.detected is False


def test_tiny_but_significant_slope_is_filtered_by_relative_threshold() -> None:
    idx = _idx(n=200)
    # Very slight, very clean upward drift: statistically significant but
    # practically negligible relative to the metric's mean value.
    values = 1000 + np.linspace(0, 2, len(idx))
    signal = detect_trend(pd.Series(values, index=idx), TrendThresholds(), metric="queue_depth")
    assert signal.detected is False


def test_insufficient_data() -> None:
    idx = _idx(n=2)
    signal = detect_trend(pd.Series([1.0, 2.0], index=idx), TrendThresholds(), metric="x")
    assert signal.detected is False
    assert signal.note == "insufficient_data"
