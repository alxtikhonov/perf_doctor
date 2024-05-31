from __future__ import annotations

import numpy as np
import pandas as pd

from perf_doctor.analysis.inflection import detect_latency_inflection
from perf_doctor.config.models import InflectionThresholds


def _idx(n=60):
    return pd.date_range("2024-01-01", periods=n, freq="10s", tz="UTC")


def test_detects_clear_inflection() -> None:
    idx = _idx()
    load = pd.Series(np.linspace(5, 200, len(idx)), index=idx)
    latency = np.where(load < 100, 40 + load * 0.1, 40 + 100 * 0.1 + (load - 100) * 1.5)
    signal = detect_latency_inflection(
        load, pd.Series(latency, index=idx), InflectionThresholds(), metric="latency_p95"
    )
    assert signal.detected is True
    assert signal.inflection_load_level is not None
    assert 70 <= signal.inflection_load_level <= 140


def test_flat_latency_has_no_inflection() -> None:
    idx = _idx()
    load = pd.Series(np.linspace(5, 200, len(idx)), index=idx)
    rng = np.random.default_rng(2)
    latency = pd.Series(50 + rng.normal(0, 1, len(idx)), index=idx)
    signal = detect_latency_inflection(load, latency, InflectionThresholds(), metric="latency_p95")
    assert signal.detected is False


def test_insufficient_data() -> None:
    idx = _idx(n=3)
    load = pd.Series([1.0, 2.0, 3.0], index=idx)
    latency = pd.Series([10.0, 11.0, 12.0], index=idx)
    signal = detect_latency_inflection(load, latency, InflectionThresholds(), metric="latency_p95")
    assert signal.detected is False
    assert signal.note == "insufficient_data"
