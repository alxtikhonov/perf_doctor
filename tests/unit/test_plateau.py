from __future__ import annotations

import numpy as np
import pandas as pd

from perf_doctor.analysis.plateau import detect_throughput_plateau
from perf_doctor.config.models import PlateauThresholds


def _ramp_index(n=60, step_seconds=10):
    return pd.date_range("2024-01-01", periods=n, freq=f"{step_seconds}s", tz="UTC")


def test_detects_clear_plateau() -> None:
    idx = _ramp_index()
    load = pd.Series(np.linspace(5, 200, len(idx)), index=idx)
    throughput = np.where(load < 100, load * 0.9, 90 + (load - 100) * 0.02)
    signal = detect_throughput_plateau(load, pd.Series(throughput, index=idx), PlateauThresholds())

    assert signal.detected is True
    assert signal.plateau_load_level is not None
    assert 90 <= signal.plateau_load_level <= 160
    assert signal.confidence > 0.5


def test_linear_scaling_has_no_plateau() -> None:
    idx = _ramp_index()
    load = pd.Series(np.linspace(5, 200, len(idx)), index=idx)
    throughput = load * 0.95 + np.random.default_rng(1).normal(0, 0.5, len(idx))
    signal = detect_throughput_plateau(load, pd.Series(throughput, index=idx), PlateauThresholds())

    assert signal.detected is False


def test_insufficient_data_is_handled_gracefully() -> None:
    idx = _ramp_index(n=3)
    load = pd.Series([1.0, 2.0, 3.0], index=idx)
    throughput = pd.Series([1.0, 2.0, 3.0], index=idx)
    signal = detect_throughput_plateau(load, throughput, PlateauThresholds())
    assert signal.detected is False
    assert signal.note == "insufficient_data"


def test_constant_load_does_not_crash() -> None:
    idx = _ramp_index(n=20)
    load = pd.Series([50.0] * 20, index=idx)
    throughput = pd.Series(np.linspace(10, 30, 20), index=idx)
    signal = detect_throughput_plateau(load, throughput, PlateauThresholds())
    assert signal.detected is False
