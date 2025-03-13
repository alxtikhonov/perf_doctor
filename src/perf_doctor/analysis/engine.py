"""Analysis engine orchestrator.

Responsibility
--------------
Run every deterministic detector (plateau, inflection, saturation, trend,
correlation) against a :class:`~perf_doctor.timeseries.normalized.NormalizedDataset`
and the project's :class:`~perf_doctor.config.models.AppConfig`, and collect
the results into a single :class:`AnalysisResult`. This is the boundary
between "numeric analysis" and "evidence assembly" (see
``perf_doctor.evidence.builder``).

Input model
-----------
- :class:`~perf_doctor.timeseries.normalized.NormalizedDataset`
- :class:`~perf_doctor.config.models.AppConfig` (thresholds + architecture
  context, for capacity lookups)

Output model
------------
:class:`AnalysisResult`: flat lists of every signal produced. This is
intentionally not yet organized by "component" or "hypothesis" -- that
organization happens in the evidence layer, which is allowed to know about
architecture semantics that this module deliberately stays agnostic to.

Algorithm
---------
1. Resolve a "load level" proxy: prefer ``active_users`` if the load test
   reported it and it actually varies; otherwise fall back to elapsed time
   since the window start (valid for any monotonic ramp test, with reduced
   interpretability if the load pattern wasn't a ramp at all -- this is
   recorded in ``AnalysisResult.load_level_source`` so it is visible
   downstream, including to a human reading the report).
2. Run throughput plateau detection once (against ``throughput_rps``).
3. Run latency inflection detection once per reported latency percentile.
4. Run saturation and trend detection once per collected metric, looking up
   each metric's capacity (if any) from the architecture context.
5. Run correlation analysis between every metric and the "primary" latency
   percentile (p95 preferred, falling back through p99/p90/p50), since
   metric-vs-user-facing-latency is the correlation the diagnosis rules
   care about most.

Limitations
-----------
This module does not prune or rank signals -- a project with twenty
metrics gets twenty saturation checks and twenty trend checks, whether or
not they turn out to matter. Filtering "signal" from "noise" is the
evidence builder's job, informed by architecture context.
"""

from __future__ import annotations

import pandas as pd
from pydantic import BaseModel, Field

from perf_doctor.analysis.correlation import compute_correlation
from perf_doctor.analysis.inflection import detect_latency_inflection
from perf_doctor.analysis.plateau import detect_throughput_plateau
from perf_doctor.analysis.saturation import detect_saturation
from perf_doctor.analysis.signals import (
    CorrelationSignal,
    InflectionSignal,
    PlateauSignal,
    SaturationSignal,
    TrendSignal,
)
from perf_doctor.analysis.trend import detect_trend
from perf_doctor.config.models import AppConfig, ArchitectureContext
from perf_doctor.timeseries.normalized import NormalizedDataset

_LATENCY_PREFERENCE = ["latency_p95_ms", "latency_p99_ms", "latency_p90_ms", "latency_p50_ms"]


class AnalysisResult(BaseModel):
    load_level_source: str
    plateau_signals: list[PlateauSignal] = Field(default_factory=list)
    inflection_signals: list[InflectionSignal] = Field(default_factory=list)
    saturation_signals: list[SaturationSignal] = Field(default_factory=list)
    trend_signals: list[TrendSignal] = Field(default_factory=list)
    correlation_signals: list[CorrelationSignal] = Field(default_factory=list)


def run_analysis(dataset: NormalizedDataset, config: AppConfig) -> AnalysisResult:
    workload = dataset.workload
    metrics = dataset.metrics
    thresholds = config.analysis

    load_level, load_level_source = _resolve_load_level(workload)

    plateau_signals: list[PlateauSignal] = []
    if "throughput_rps" in workload.columns:
        plateau_signals.append(
            detect_throughput_plateau(load_level, workload["throughput_rps"], thresholds.plateau)
        )

    inflection_signals: list[InflectionSignal] = []
    for col in workload.columns:
        if col.startswith("latency_") and col.endswith("_ms"):
            inflection_signals.append(
                detect_latency_inflection(
                    load_level, workload[col], thresholds.inflection, metric=col
                )
            )

    saturation_signals: list[SaturationSignal] = []
    trend_signals: list[TrendSignal] = []
    for col in metrics.columns:
        capacity = _capacity_for_metric(config.architecture, col)
        saturation_signals.append(
            detect_saturation(metrics[col], thresholds.saturation, metric=col, capacity=capacity)
        )
        trend_signals.append(detect_trend(metrics[col], thresholds.trend, metric=col))

    if "error_rate" in workload.columns:
        trend_signals.append(
            detect_trend(workload["error_rate"], thresholds.trend, metric="error_rate")
        )

    correlation_signals: list[CorrelationSignal] = []
    primary_latency_col = _pick_primary_latency(workload.columns)
    if primary_latency_col is not None:
        for col in metrics.columns:
            correlation_signals.append(
                compute_correlation(
                    metrics[col],
                    workload[primary_latency_col],
                    thresholds.correlation,
                    x_metric=col,
                    y_metric=primary_latency_col,
                )
            )

    return AnalysisResult(
        load_level_source=load_level_source,
        plateau_signals=plateau_signals,
        inflection_signals=inflection_signals,
        saturation_signals=saturation_signals,
        trend_signals=trend_signals,
        correlation_signals=correlation_signals,
    )


def _resolve_load_level(workload: pd.DataFrame) -> tuple[pd.Series, str]:
    if "active_users" in workload.columns and workload["active_users"].nunique(dropna=True) >= 4:
        return workload["active_users"], "active_users"

    if workload.empty:
        return pd.Series(dtype="float64"), "elapsed_time"

    start = workload.index.min()
    elapsed = pd.Series(
        [(ts - start).total_seconds() for ts in workload.index], index=workload.index
    )
    return elapsed, "elapsed_time"


def _capacity_for_metric(architecture: ArchitectureContext, metric_name: str) -> float | None:
    component_name = architecture.component_for_metric(metric_name)
    if component_name is None:
        return None
    component = architecture.get(component_name)
    if component is None:
        return None
    return component.metric_capacities.get(metric_name)


def _pick_primary_latency(columns: pd.Index) -> str | None:
    for candidate in _LATENCY_PREFERENCE:
        if candidate in columns:
            return candidate
    return None
