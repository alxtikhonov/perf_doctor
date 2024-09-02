"""Hypothesis model.

Responsibility
--------------
Define the shape of a single engineering hypothesis -- the tool's final
output, whether produced by the deterministic rule engine alone or refined
by an optional AI pass on top of it (see ``perf_doctor.ai``). The schema is
identical in both cases: AI is never allowed to add fields, only to fill in
the same structure using the same evidence.

Design rationale
-----------------
Every field required here maps directly to a requirement from the project
brief: a hypothesis is not just "what's wrong" but a falsifiable claim with
its own evidence, its own counter-evidence, named alternatives, a
confidence level, and -- most importantly -- a concrete next experiment
that would move it from "hypothesis" to "validated finding" or rule it out.
perf-doctor never reports a finding as fact; ``status`` starts at
``"hypothesis"`` and can only become ``"validated"`` or ``"refuted"``
through recorded experiment comparison (see
``perf_doctor.experiment.compare``), never through analysis alone.

Limitations
-----------
This is a flat, single-primary-cause model: perf-doctor proposes one
primary hypothesis plus ranked alternatives, not a multi-cause dependency
graph. Compound bottlenecks (two components saturating near-simultaneously)
show up as two separate hypotheses with overlapping evidence rather than
one combined hypothesis -- kept deliberately simple over being maximally
expressive.
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

HypothesisStatus = Literal["hypothesis", "validated", "refuted"]
ConfidenceLevel = Literal["low", "medium", "high"]


class AlternativeHypothesis(BaseModel):
    label: str
    rationale: str
    confidence: ConfidenceLevel


class RecommendedExperiment(BaseModel):
    """The smallest next engineering experiment that would validate or
    refute the primary hypothesis -- never an automated infrastructure
    change, always a description of what a human should try next."""

    description: str
    variables_to_keep_constant: list[str] = Field(default_factory=list)
    metrics_to_observe: list[str] = Field(default_factory=list)
    expected_result_if_correct: str
    expected_result_if_wrong: str


class Hypothesis(BaseModel):
    generated_at: datetime
    status: HypothesisStatus = "hypothesis"
    component: str | None
    primary_hypothesis: str
    rationale: str
    supporting_evidence_categories: list[str] = Field(default_factory=list)
    contradictory_or_missing_evidence: list[str] = Field(default_factory=list)
    alternative_hypotheses: list[AlternativeHypothesis] = Field(default_factory=list)
    confidence: ConfidenceLevel
    confidence_score: float = Field(ge=0.0, le=1.0)
    recommended_experiment: RecommendedExperiment
    produced_by: Literal["rule_engine", "ai"] = "rule_engine"


class DiagnosisResult(BaseModel):
    """Every hypothesis the rule engine could support, ranked by score.
    ``hypotheses[0]`` (if any) is the primary hypothesis; the rest are
    reported as alternatives / lower-confidence leads, never discarded."""

    generated_at: datetime
    hypotheses: list[Hypothesis] = Field(default_factory=list)

    @property
    def primary(self) -> Hypothesis | None:
        return self.hypotheses[0] if self.hypotheses else None

    @property
    def is_inconclusive(self) -> bool:
        """True when the engine could not attribute a bottleneck to any
        specific component. The rule engine always returns at least one
        hypothesis (never an empty list) -- the fallback "insufficient
        evidence" hypothesis is recognizable by having no ``component``,
        which is otherwise always set on a rule-engine hypothesis."""
        if not self.hypotheses:
            return True
        return len(self.hypotheses) == 1 and self.hypotheses[0].component is None
