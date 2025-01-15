"""Baseline vs. optimized experiment comparison.

Responsibility
--------------
Compare two stored experiments -- a "baseline" (the run that produced a
hypothesis) and a "candidate" (a later run, normally after applying the
hypothesis's recommended experiment) -- and determine whether the outcome
supports, contradicts, or is inconclusive about the baseline hypothesis.
This is the mechanism by which a :class:`~perf_doctor.diagnosis.hypothesis.Hypothesis`
can ever move from ``status="hypothesis"`` to ``"validated"`` or
``"refuted"`` -- see the design note in
``perf_doctor.diagnosis.hypothesis`` for why that transition is
deliberately gated on this comparison rather than on analysis confidence
alone.

Input model
-----------
Two :class:`~perf_doctor.experiment.model.Experiment` records loaded from
the :class:`~perf_doctor.experiment.store.ExperimentStore`.

Output model
------------
:class:`ComparisonResult`: throughput/latency/error-rate deltas, and an
``outcome`` classification, plus ``updated_baseline_hypothesis`` -- a copy
of the baseline's primary hypothesis with ``status`` updated according to
that outcome (left as ``"hypothesis"`` when the comparison is inconclusive).

Algorithm
---------
1. Compute mean throughput, mean p95-equivalent latency (first available
   percentile in preference order), and mean error rate from each
   experiment's stored normalized dataset, and their percentage deltas.
2. Look at whether the baseline's primary component still shows *any*
   direct evidence category (saturation / queue growth / wait-time growth /
   strong correlation) in the candidate's evidence bundle.
3. Classify:
   - baseline was itself inconclusive -> ``"baseline_inconclusive"``
   - throughput improved by at least ``throughput_improvement_threshold_pct``
     *and* the baseline component's direct evidence is gone or reduced in
     the candidate -> ``"validated"``
   - throughput did *not* improve meaningfully *despite* the baseline
     component's direct evidence being gone in the candidate ->
     ``"refuted"`` (the presumed fix removed the signal but didn't help,
     so the component wasn't the true limiting factor)
   - the baseline component's direct evidence is still present in the
     candidate, essentially unchanged -> ``"unresolved"`` (consistent with
     the hypothesis, but the experiment didn't yet test it conclusively)
   - the candidate's own primary component differs from the baseline's ->
     ``"different_bottleneck_emerged"``
   - anything else -> ``"inconclusive"``

Limitations
-----------
This comparison has no knowledge of *what specific change* was made
between the baseline and candidate runs (e.g. "pool size 50 -> 75") --
that context lives in the human-readable ``label`` the user gives each
experiment. The classification is purely outcome-based.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel

from perf_doctor.diagnosis.hypothesis import Hypothesis
from perf_doctor.experiment.model import Experiment

ComparisonOutcome = Literal[
    "validated",
    "refuted",
    "unresolved",
    "different_bottleneck_emerged",
    "baseline_inconclusive",
    "inconclusive",
]

_DIRECT_CATEGORIES = {"saturation", "queue_growth", "wait_time_growth", "strong_correlation"}
_LATENCY_PREFERENCE = ["latency_p95_ms", "latency_p99_ms", "latency_p90_ms", "latency_p50_ms"]


class ComparisonResult(BaseModel):
    baseline_id: str
    candidate_id: str
    throughput_delta_pct: float | None
    latency_delta_pct: float | None
    error_rate_delta_pct: float | None
    outcome: ComparisonOutcome
    summary: str
    updated_baseline_hypothesis: Hypothesis | None = None


def compare_experiments(
    baseline: Experiment,
    candidate: Experiment,
    throughput_improvement_threshold_pct: float = 10.0,
) -> ComparisonResult:
    throughput_delta = _mean_delta_pct(baseline, candidate, "throughput_rps")
    latency_delta = _mean_delta_pct(baseline, candidate, _pick_latency_column(baseline))
    error_delta = _mean_delta_pct(baseline, candidate, "error_rate")

    baseline_primary = baseline.diagnosis.primary
    candidate_primary = candidate.diagnosis.primary

    if baseline_primary is None or baseline_primary.component is None:
        return ComparisonResult(
            baseline_id=baseline.metadata.id,
            candidate_id=candidate.metadata.id,
            throughput_delta_pct=throughput_delta,
            latency_delta_pct=latency_delta,
            error_rate_delta_pct=error_delta,
            outcome="baseline_inconclusive",
            summary=(
                "The baseline experiment had no primary hypothesis to validate; "
                "nothing to compare against."
            ),
        )

    component = baseline_primary.component
    candidate_still_shows_direct_evidence = any(
        item.component == component and item.category in _DIRECT_CATEGORIES
        for item in candidate.evidence.items
    )
    throughput_improved = (
        throughput_delta is not None and throughput_delta >= throughput_improvement_threshold_pct
    )
    different_component = (
        candidate_primary is not None
        and candidate_primary.component is not None
        and candidate_primary.component != component
    )

    if different_component and candidate_primary is not None:
        outcome: ComparisonOutcome = "different_bottleneck_emerged"
        summary = (
            f"'{component}' no longer shows as the primary bottleneck; the candidate run's "
            f"top hypothesis now points at '{candidate_primary.component}' instead."
        )
    elif throughput_improved and not candidate_still_shows_direct_evidence:
        outcome = "validated"
        summary = (
            f"Throughput improved by {throughput_delta:.1f}% and '{component}' no longer shows "
            "direct evidence of being a bottleneck -- consistent with the baseline hypothesis."
        )
    elif (not throughput_improved) and not candidate_still_shows_direct_evidence:
        outcome = "refuted"
        summary = (
            f"'{component}''s bottleneck signature is gone in the candidate run, but throughput "
            f"did not meaningfully improve ({_fmt_pct(throughput_delta)}) -- the evidence no "
            f"longer supports '{component}' as the limiting factor."
        )
    elif candidate_still_shows_direct_evidence:
        outcome = "unresolved"
        summary = (
            f"'{component}' still shows direct bottleneck evidence in the candidate run; the "
            "experiment does not yet give a conclusive validate/refute signal."
        )
    else:
        outcome = "inconclusive"
        summary = "The comparison did not produce a clear validate/refute/unresolved signal."

    updated_hypothesis = None
    if outcome in ("validated", "refuted"):
        updated_hypothesis = baseline_primary.model_copy(
            update={"status": outcome, "generated_at": datetime.now(tz=UTC)}
        )

    return ComparisonResult(
        baseline_id=baseline.metadata.id,
        candidate_id=candidate.metadata.id,
        throughput_delta_pct=throughput_delta,
        latency_delta_pct=latency_delta,
        error_rate_delta_pct=error_delta,
        outcome=outcome,
        summary=summary,
        updated_baseline_hypothesis=updated_hypothesis,
    )


def _pick_latency_column(experiment: Experiment) -> str:
    workload_columns = experiment.normalized_dataset.get("workload", {})
    for candidate_col in _LATENCY_PREFERENCE:
        if candidate_col in workload_columns:
            return candidate_col
    return "latency_p95_ms"


def _mean_delta_pct(baseline: Experiment, candidate: Experiment, column: str) -> float | None:
    baseline_mean = _mean_of_column(baseline, column)
    candidate_mean = _mean_of_column(candidate, column)
    if baseline_mean is None or candidate_mean is None or baseline_mean == 0:
        return None
    return float((candidate_mean - baseline_mean) / abs(baseline_mean) * 100.0)


def _mean_of_column(experiment: Experiment, column: str) -> float | None:
    points = experiment.normalized_dataset.get("workload", {}).get(column)
    if not points:
        return None
    values: list[float] = [p["v"] for p in points if p.get("v") is not None]
    if not values:
        return None
    return float(sum(values) / len(values))


def _fmt_pct(value: float | None) -> str:
    if value is None:
        return "unknown change"
    return f"{value:+.1f}%"
