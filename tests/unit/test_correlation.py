from __future__ import annotations

import numpy as np
import pandas as pd

from perf_doctor.analysis.correlation import compute_correlation
from perf_doctor.config.models import CorrelationThresholds


def _idx(n=40):
    return pd.date_range("2024-01-01", periods=n, freq="10s", tz="UTC")


def test_strong_linear_correlation_detected() -> None:
    idx = _idx()
    x = pd.Series(np.linspace(0, 100, len(idx)), index=idx)
    y = pd.Series(np.linspace(0, 100, len(idx)) * 2 + 5, index=idx)
    signal = compute_correlation(x, y, CorrelationThresholds(), "db_pool_wait_ms", "latency_p95")
    assert signal.detected is True
    assert signal.pearson_r is not None and signal.pearson_r > 0.95
    assert signal.spearman_r is not None and signal.spearman_r > 0.95


def test_monotonic_nonlinear_relationship_favors_spearman() -> None:
    idx = _idx()
    x = pd.Series(np.linspace(0, 100, len(idx)), index=idx)
    y = pd.Series(np.linspace(0, 100, len(idx)) ** 3, index=idx)
    signal = compute_correlation(x, y, CorrelationThresholds(), "load", "latency")
    assert signal.spearman_r is not None and signal.spearman_r > 0.95


def test_no_correlation_between_unrelated_series() -> None:
    idx = _idx()
    rng = np.random.default_rng(5)
    x = pd.Series(rng.normal(0, 1, len(idx)), index=idx)
    y = pd.Series(rng.normal(0, 1, len(idx)), index=idx)
    signal = compute_correlation(x, y, CorrelationThresholds(), "metric_a", "metric_b")
    assert signal.detected is False


def test_insufficient_data() -> None:
    idx = _idx(n=3)
    x = pd.Series([1.0, 2.0, 3.0], index=idx)
    y = pd.Series([1.0, 2.0, 3.0], index=idx)
    signal = compute_correlation(x, y, CorrelationThresholds(), "a", "b")
    assert signal.detected is False
    assert signal.note == "insufficient_data"


def test_constant_series_has_no_variation() -> None:
    idx = _idx()
    x = pd.Series([5.0] * len(idx), index=idx)
    y = pd.Series(np.linspace(0, 100, len(idx)), index=idx)
    signal = compute_correlation(x, y, CorrelationThresholds(), "a", "b")
    assert signal.detected is False
    assert signal.note == "no_variation"
