"""Evidence builder.

Responsibility
--------------
Translate an :class:`~perf_doctor.analysis.engine.AnalysisResult` into an
:class:`~perf_doctor.evidence.model.EvidenceBundle`, resolving each metric
to its architecture component where possible and writing a short, factual
description for every item.

Input model
-----------
- :class:`~perf_doctor.analysis.engine.AnalysisResult`
- :class:`~perf_doctor.config.models.ArchitectureContext` (for component
  resolution)
- The dataset's time window (start/end), passed through for provenance.

Output model
------------
:class:`~perf_doctor.evidence.model.EvidenceBundle`.

Algorithm
---------
- ``throughput_plateau`` / ``latency_inflection``: one item per detected
  signal, system-level (no component -- these describe end-to-end
  behavior, not a single component).
- ``saturation``: one item per *detected* saturation signal, resolved to a
  component via the architecture context (falling back to the raw metric
  name if the metric isn't declared against any component).
- ``absence_of_saturation``: one item per saturation signal that was
  *not* detected but had real data (``note is None``), so the rule engine
  can use "component X was not saturated" as corroborating evidence for
  hypotheses about other components.
- ``queue_growth`` / ``wait_time_growth`` / ``increasing_errors`` /
  ``resource_trend``: trend signals are classified by metric name using
  simple keyword heuristics (``lag``/``queue``/``depth``/``backlog`` ->
  queue growth, ``wait`` -> wait-time growth, ``error_rate`` -> increasing
  errors, everything else -> generic resource trend).
- ``strong_correlation``: one item per detected correlation signal.

Limitations
-----------
The queue/wait-time keyword classification is a heuristic over metric
names, not a structural fact -- a project whose metric naming doesn't
follow these conventions will see those trends land in the generic
``resource_trend`` bucket instead, which is still valid evidence, just
less specifically labeled.
"""

from __future__ import annotations

from datetime import UTC, datetime

from perf_doctor.analysis.engine import AnalysisResult
from perf_doctor.config.models import ArchitectureContext
from perf_doctor.evidence.model import EvidenceBundle, EvidenceCategory, EvidenceItem

_QUEUE_KEYWORDS = ("lag", "queue", "depth", "backlog")
_WAIT_KEYWORDS = ("wait",)


def build_evidence(
    analysis: AnalysisResult,
    architecture: ArchitectureContext,
    window_start: datetime,
    window_end: datetime,
) -> EvidenceBundle:
    items: list[EvidenceItem] = []

    for plateau_signal in analysis.plateau_signals:
        if not plateau_signal.detected:
            continue
        growth_rate_pct = _pct(
            plateau_signal.post_plateau_growth_rate, plateau_signal.baseline_growth_rate
        )
        items.append(
            EvidenceItem(
                category="throughput_plateau",
                component=None,
                metric=plateau_signal.metric,
                description=(
                    f"Throughput plateaued near {plateau_signal.plateau_throughput:.1f} rps "
                    f"once load reached approximately {plateau_signal.plateau_load_level:.0f} "
                    f"({analysis.load_level_source}); growth rate dropped to "
                    f"{growth_rate_pct} of its earlier rate."
                ),
                confidence=plateau_signal.confidence,
                detail={
                    "plateau_throughput": plateau_signal.plateau_throughput,
                    "plateau_load_level": plateau_signal.plateau_load_level,
                    "baseline_growth_rate": plateau_signal.baseline_growth_rate,
                    "post_plateau_growth_rate": plateau_signal.post_plateau_growth_rate,
                },
            )
        )

    for inflection_signal in analysis.inflection_signals:
        if not inflection_signal.detected:
            continue
        items.append(
            EvidenceItem(
                category="latency_inflection",
                component=None,
                metric=inflection_signal.metric,
                description=(
                    f"{inflection_signal.metric} inflected upward around load level "
                    f"{inflection_signal.inflection_load_level:.0f}, rising from "
                    f"~{inflection_signal.latency_before:.0f}ms to "
                    f"~{inflection_signal.latency_after:.0f}ms."
                ),
                confidence=inflection_signal.confidence,
                detail={
                    "inflection_load_level": inflection_signal.inflection_load_level,
                    "latency_before": inflection_signal.latency_before,
                    "latency_after": inflection_signal.latency_after,
                    "slope_ratio": inflection_signal.slope_ratio,
                },
            )
        )

    saturated_components: set[str] = set()
    for saturation_signal in analysis.saturation_signals:
        component = (
            architecture.component_for_metric(saturation_signal.metric) or saturation_signal.metric
        )
        if saturation_signal.detected:
            saturated_components.add(component)
            items.append(
                EvidenceItem(
                    category="saturation",
                    component=component,
                    metric=saturation_signal.metric,
                    description=(
                        f"{saturation_signal.metric} stayed at or above "
                        f"{saturation_signal.threshold_ratio:.0%} of capacity for "
                        f"{saturation_signal.saturated_fraction:.0%} of the observed window "
                        f"(peak {saturation_signal.peak_ratio:.0%})."
                    ),
                    confidence=saturation_signal.confidence,
                    detail={
                        "saturated_fraction": saturation_signal.saturated_fraction,
                        "peak_ratio": saturation_signal.peak_ratio,
                        "threshold_ratio": saturation_signal.threshold_ratio,
                    },
                )
            )
        elif saturation_signal.note is None:
            items.append(
                EvidenceItem(
                    category="absence_of_saturation",
                    component=component,
                    metric=saturation_signal.metric,
                    description=(
                        f"{saturation_signal.metric} did not show sustained saturation "
                        f"(peak {saturation_signal.peak_ratio:.0%}, saturated for "
                        f"{saturation_signal.saturated_fraction:.0%} of the window)."
                    ),
                    confidence=1.0 - saturation_signal.saturated_fraction,
                    detail={
                        "saturated_fraction": saturation_signal.saturated_fraction,
                        "peak_ratio": saturation_signal.peak_ratio,
                    },
                )
            )

    for trend_signal in analysis.trend_signals:
        if not trend_signal.detected:
            continue
        trend_component = architecture.component_for_metric(trend_signal.metric)
        trend_category = _classify_trend(trend_signal.metric)
        items.append(
            EvidenceItem(
                category=trend_category,
                component=trend_component,
                metric=trend_signal.metric,
                description=(
                    f"{trend_signal.metric} showed a statistically significant "
                    f"{trend_signal.direction} trend over the window "
                    f"(relative change ~{trend_signal.relative_slope:.0%}, "
                    f"p={trend_signal.p_value:.3g})."
                ),
                confidence=trend_signal.confidence,
                detail={
                    "slope": trend_signal.slope,
                    "relative_slope": trend_signal.relative_slope,
                    "p_value": trend_signal.p_value,
                },
            )
        )

    for correlation_signal in analysis.correlation_signals:
        if not correlation_signal.detected:
            continue
        correlation_component = architecture.component_for_metric(correlation_signal.x_metric)
        items.append(
            EvidenceItem(
                category="strong_correlation",
                component=correlation_component,
                metric=correlation_signal.x_metric,
                description=(
                    f"{correlation_signal.x_metric} correlates strongly with "
                    f"{correlation_signal.y_metric} "
                    f"(Pearson r={correlation_signal.pearson_r:.2f}, "
                    f"Spearman rho={correlation_signal.spearman_r:.2f})."
                ),
                confidence=correlation_signal.confidence,
                detail={
                    "pearson_r": correlation_signal.pearson_r,
                    "spearman_r": correlation_signal.spearman_r,
                    "y_metric": correlation_signal.y_metric,
                },
            )
        )

    components_without_saturation = [
        c for c in architecture.component_names() if c not in saturated_components
    ]

    return EvidenceBundle(
        generated_at=datetime.now(tz=UTC),
        load_level_source=analysis.load_level_source,
        window_start=window_start,
        window_end=window_end,
        items=items,
        components_without_saturation=sorted(components_without_saturation),
    )


def _classify_trend(metric_name: str) -> EvidenceCategory:
    lower = metric_name.lower()
    if lower == "error_rate":
        return "increasing_errors"
    if any(kw in lower for kw in _QUEUE_KEYWORDS):
        return "queue_growth"
    if any(kw in lower for kw in _WAIT_KEYWORDS):
        return "wait_time_growth"
    return "resource_trend"


def _pct(numerator: float | None, denominator: float | None) -> str:
    if numerator is None or denominator in (None, 0):
        return "an unknown fraction"
    return f"{(numerator / denominator):.0%}"
