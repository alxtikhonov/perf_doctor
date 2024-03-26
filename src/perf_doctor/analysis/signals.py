"""Signal models shared by every deterministic detector.

Responsibility
--------------
Define the structured output type each analysis detector
(plateau/inflection/saturation/trend/correlation) returns. These are the
atomic, falsifiable observations that the evidence builder later assembles
into :class:`~perf_doctor.evidence.model.Evidence`.

Design note
-----------
Every signal has a ``detected: bool`` and a ``confidence: float in [0, 1]``.
A signal with ``detected=False`` is still meaningful -- "no saturation
observed on this metric" is itself evidence (see the "absence of
saturation in competing components" requirement in the diagnosis rules).
"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel


class PlateauSignal(BaseModel):
    metric: str = "throughput_rps"
    detected: bool
    plateau_start: datetime | None = None
    plateau_load_level: float | None = None
    plateau_throughput: float | None = None
    baseline_growth_rate: float | None = None
    post_plateau_growth_rate: float | None = None
    confidence: float = 0.0
    note: str | None = None


class InflectionSignal(BaseModel):
    metric: str
    detected: bool
    inflection_start: datetime | None = None
    inflection_load_level: float | None = None
    latency_before: float | None = None
    latency_after: float | None = None
    slope_ratio: float | None = None
    confidence: float = 0.0
    note: str | None = None


class SaturationSignal(BaseModel):
    metric: str
    detected: bool
    saturation_start: datetime | None = None
    saturated_fraction: float = 0.0
    peak_ratio: float | None = None
    threshold_ratio: float = 0.0
    confidence: float = 0.0
    note: str | None = None


class TrendSignal(BaseModel):
    metric: str
    detected: bool
    direction: str | None = None  # "increasing" | "decreasing"
    slope: float | None = None
    r_value: float | None = None
    p_value: float | None = None
    relative_slope: float | None = None
    confidence: float = 0.0
    note: str | None = None


class CorrelationSignal(BaseModel):
    x_metric: str
    y_metric: str
    detected: bool
    pearson_r: float | None = None
    pearson_p: float | None = None
    spearman_r: float | None = None
    spearman_p: float | None = None
    confidence: float = 0.0
    note: str | None = None
