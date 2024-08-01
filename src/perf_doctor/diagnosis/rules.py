"""Rule-based diagnosis engine.

Responsibility
--------------
Score every declared architecture component as a bottleneck candidate using
only the evidence bundle -- no AI -- and promote the highest-scoring
candidate(s) that cross a minimum independent-signal bar into hypotheses.

Why "independent signal count", not "any saturation"
-------------------------------------------------------
The project brief is explicit: **a high resource utilization value alone is
not sufficient evidence of a bottleneck.** A component can run hot simply
because it has less headroom, without being what's actually limiting
end-to-end throughput. This engine therefore never promotes a hypothesis on
saturation alone -- it requires at least ``min_independent_signals_for_primary``
(default 2, floor enforced at 2) distinct evidence categories, at least one
of which must be evidence *tied to that specific component*
(saturation, queue growth, wait-time growth, or strong correlation).
System-level signals (throughput plateau, latency inflection, increasing
errors) and elimination evidence (absence of saturation elsewhere) count
toward the total, but cannot promote a hypothesis on their own -- they
corroborate an attribution, they do not create one.

Input model
-----------
:class:`~perf_doctor.evidence.model.EvidenceBundle` and
:class:`~perf_doctor.config.models.ArchitectureContext` +
:class:`~perf_doctor.config.models.AnalysisThresholds`.

Output model
------------
:class:`~perf_doctor.diagnosis.hypothesis.DiagnosisResult`. If no candidate
crosses the promotion threshold, the result contains exactly one
low-confidence "insufficient evidence" hypothesis rather than an empty list
-- perf-doctor always says *something* explainable, even when that
something is "we don't know yet, and here's what would tell us."

Algorithm
---------
1. Compute two system-level booleans: was a throughput plateau detected,
   and was a latency inflection detected. These gate the whole exercise --
   see :func:`diagnose`.
2. For every architecture component, gather its evidence categories.
3. Skip components with zero *direct* evidence categories -- there is
   nothing to build a specific hypothesis on.
4. Score remaining candidates (see module docstring for what counts).
5. Sort by score descending; promote every candidate at or above the
   threshold. If none qualify, return the inconclusive hypothesis.
6. For each promoted candidate, build a full :class:`Hypothesis` using its
   component's archetype template (see ``perf_doctor.diagnosis.archetypes``),
   listing missing evidence categories and demoting non-promoted or
   lower-ranked candidates to ``alternative_hypotheses``.

Limitations
-----------
- Component scoring is independent across components; the engine does not
  model that two components sharing a dependency edge might legitimately
  both show partial evidence because of a single upstream cause.
- Thresholds are global, not per-archetype; a project that wants CPU
  saturation to require stronger evidence than pool saturation must express
  that via ``per_metric_threshold`` in the saturation config, not here.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime

from perf_doctor.config.models import AnalysisThresholds, ArchitectureComponent, ArchitectureContext
from perf_doctor.diagnosis.archetypes import archetype_for_kind
from perf_doctor.diagnosis.hypothesis import (
    AlternativeHypothesis,
    ConfidenceLevel,
    DiagnosisResult,
    Hypothesis,
    RecommendedExperiment,
)
from perf_doctor.evidence.model import EvidenceBundle

_DIRECT_CATEGORIES = ("saturation", "queue_growth", "wait_time_growth", "strong_correlation")
_ALL_SCORABLE_CATEGORIES = (
    "throughput_plateau",
    "latency_inflection",
    "saturation",
    "queue_growth",
    "wait_time_growth",
    "strong_correlation",
    "increasing_errors",
    "absence_of_saturation",
)


@dataclass
class _Candidate:
    component: ArchitectureComponent
    score: int
    used_categories: list[str] = field(default_factory=list)
    direct_categories: set[str] = field(default_factory=set)
    missing_direct_categories: set[str] = field(default_factory=set)
    absent_elsewhere: list[str] = field(default_factory=list)


def diagnose(
    evidence: EvidenceBundle,
    architecture: ArchitectureContext,
    thresholds: AnalysisThresholds,
) -> DiagnosisResult:
    now = datetime.now(tz=UTC)
    plateau_detected = bool(evidence.items_by_category("throughput_plateau"))
    inflection_detected = bool(evidence.items_by_category("latency_inflection"))
    errors_detected = bool(evidence.items_by_category("increasing_errors"))

    candidates = _score_candidates(
        evidence, architecture, plateau_detected, inflection_detected, errors_detected
    )
    candidates.sort(key=lambda c: c.score, reverse=True)

    threshold = max(2, thresholds.min_independent_signals_for_primary)
    promoted = [c for c in candidates if c.score >= threshold]

    if not promoted:
        return DiagnosisResult(
            generated_at=now,
            hypotheses=[
                _inconclusive_hypothesis(
                    evidence, plateau_detected, inflection_detected, candidates, now
                )
            ],
        )

    remaining_for_alternatives = [c for c in candidates if c not in promoted]
    hypotheses = [
        _build_hypothesis(candidate, evidence, promoted, remaining_for_alternatives, now)
        for candidate in promoted
    ]
    return DiagnosisResult(generated_at=now, hypotheses=hypotheses)


def _score_candidates(
    evidence: EvidenceBundle,
    architecture: ArchitectureContext,
    plateau_detected: bool,
    inflection_detected: bool,
    errors_detected: bool,
) -> list[_Candidate]:
    candidates: list[_Candidate] = []
    for component in architecture.components:
        categories = evidence.categories_for_component(component.name)
        direct = categories & set(_DIRECT_CATEGORIES)
        if not direct:
            continue

        score = 0
        used: list[str] = []

        if plateau_detected:
            score += 1
            used.append("throughput_plateau")
        if inflection_detected:
            score += 1
            used.append("latency_inflection")
        for cat in _DIRECT_CATEGORIES:
            if cat in categories:
                score += 1
                used.append(cat)
        if errors_detected:
            score += 1
            used.append("increasing_errors")

        absent_elsewhere = [
            c for c in evidence.components_without_saturation if c != component.name
        ]
        if absent_elsewhere:
            score += 1
            used.append("absence_of_saturation")

        candidates.append(
            _Candidate(
                component=component,
                score=score,
                used_categories=used,
                direct_categories={str(c) for c in direct},
                missing_direct_categories=set(_DIRECT_CATEGORIES) - {str(c) for c in direct},
                absent_elsewhere=absent_elsewhere,
            )
        )
    return candidates


def _confidence_for_score(score: int) -> tuple[ConfidenceLevel, float]:
    if score >= 5:
        return "high", min(0.95, 0.15 * score + 0.2)
    if score >= 3:
        return "medium", min(0.75, 0.13 * score + 0.15)
    return "low", min(0.5, 0.15 * score)


def _build_hypothesis(
    candidate: _Candidate,
    evidence: EvidenceBundle,
    promoted: list[_Candidate],
    remaining: list[_Candidate],
    now: datetime,
) -> Hypothesis:
    archetype = archetype_for_kind(candidate.component.kind)
    name = candidate.component.name
    confidence, confidence_score = _confidence_for_score(candidate.score)

    contradictory: list[str] = []
    for missing_cat in sorted(candidate.missing_direct_categories):
        contradictory.append(f"No '{missing_cat}' evidence observed for '{name}'.")
    if not candidate.absent_elsewhere:
        contradictory.append(
            "No competing component currently shows absence of saturation, so elimination "
            "evidence is weak -- other components may be equally plausible."
        )

    alternatives: list[AlternativeHypothesis] = []
    for other in promoted:
        if other is candidate:
            continue
        other_archetype = archetype_for_kind(other.component.kind)
        other_confidence, _ = _confidence_for_score(other.score)
        alternatives.append(
            AlternativeHypothesis(
                label=_fmt(other_archetype.hypothesis_template, other.component.name),
                rationale=f"Also crossed the promotion threshold with score {other.score}.",
                confidence=other_confidence,
            )
        )
    for other in sorted(remaining, key=lambda c: c.score, reverse=True)[:2]:
        other_archetype = archetype_for_kind(other.component.kind)
        alternatives.append(
            AlternativeHypothesis(
                label=_fmt(other_archetype.hypothesis_template, other.component.name),
                rationale=(
                    f"Has some direct evidence ({', '.join(sorted(other.direct_categories))}) "
                    f"but did not reach the promotion threshold (score {other.score})."
                ),
                confidence="low",
            )
        )

    experiment = RecommendedExperiment(
        description=_fmt(archetype.experiment_description_template, name),
        variables_to_keep_constant=[_fmt(v, name) for v in archetype.variables_to_keep_constant],
        metrics_to_observe=[_fmt(m, name) for m in archetype.metrics_to_observe_template],
        expected_result_if_correct=_fmt(archetype.expected_if_correct, name),
        expected_result_if_wrong=_fmt(archetype.expected_if_wrong, name),
    )

    return Hypothesis(
        generated_at=now,
        component=name,
        primary_hypothesis=_fmt(archetype.hypothesis_template, name),
        rationale=_fmt(archetype.rationale_template, name),
        supporting_evidence_categories=candidate.used_categories,
        contradictory_or_missing_evidence=contradictory,
        alternative_hypotheses=alternatives,
        confidence=confidence,
        confidence_score=confidence_score,
        recommended_experiment=experiment,
        produced_by="rule_engine",
    )


def _inconclusive_hypothesis(
    evidence: EvidenceBundle,
    plateau_detected: bool,
    inflection_detected: bool,
    candidates: list[_Candidate],
    now: datetime,
) -> Hypothesis:
    missing: list[str] = []
    if not plateau_detected:
        missing.append("No throughput plateau was observed across the tested load range.")
    if not inflection_detected:
        missing.append("No latency inflection was observed across the tested load range.")
    if not evidence.items_by_category("saturation"):
        missing.append("No declared component showed sustained resource saturation.")
    if not missing:
        missing.append(
            "Some individual signals were present, but no single component accumulated "
            "enough independent evidence to cross the promotion threshold -- see "
            "alternatives below."
        )

    alternatives = [
        AlternativeHypothesis(
            label=f"'{c.component.name}' may be involved but is under-evidenced",
            rationale=(
                f"Direct evidence categories observed: "
                f"{', '.join(sorted(c.direct_categories)) or 'none'} "
                f"(score {c.score})."
            ),
            confidence="low",
        )
        for c in sorted(candidates, key=lambda c: c.score, reverse=True)[:3]
    ]

    experiment = RecommendedExperiment(
        description=(
            "Extend the load test beyond the currently tested range (higher concurrency "
            "and/or longer soak) until a plateau, latency inflection, or resource "
            "saturation actually appears; in parallel, check that every architecturally "
            "significant component has metrics coverage in the Prometheus config."
        ),
        variables_to_keep_constant=[
            "deployment topology and instance sizing",
            "test scenario / request mix",
            "environment and dataset/fixtures",
        ],
        metrics_to_observe=[
            "throughput_rps",
            "latency p95/p99",
            "utilization for every declared architecture component",
        ],
        expected_result_if_correct=(
            "Pushing load further reveals a plateau/inflection/saturation signature that "
            "attributes cleanly to a specific component."
        ),
        expected_result_if_wrong=(
            "Throughput continues to scale linearly with no new saturation even at "
            "significantly higher load, suggesting the system has more headroom than this "
            "test explored, or the true constraint sits outside currently instrumented "
            "components."
        ),
    )

    return Hypothesis(
        generated_at=now,
        component=None,
        primary_hypothesis=(
            "No component shows sufficient independent evidence of being a scaling "
            "bottleneck within the tested load range."
        ),
        rationale=(
            "perf-doctor requires multiple independent signals before attributing a "
            "bottleneck to a specific component; a single high-utilization reading is not "
            "treated as sufficient on its own."
        ),
        supporting_evidence_categories=[],
        contradictory_or_missing_evidence=missing,
        alternative_hypotheses=alternatives,
        confidence="low",
        confidence_score=0.1,
        recommended_experiment=experiment,
        produced_by="rule_engine",
    )


def _fmt(template: str, component_name: str) -> str:
    return template.format(component=component_name)
