"""AI request/response schema.

Responsibility
--------------
Define exactly what perf-doctor is allowed to send to an AI provider
(:class:`AIAnalysisRequest`) and exactly what shape a provider's structured
response must take (:class:`AIHypothesisPayload`).

Design rationale
-----------------
``AIAnalysisRequest`` is deliberately a *closed* set of fields: an evidence
summary, the deterministic diagnosis (all candidates, not just the winner),
and a trimmed architecture summary. There is no field for a normalized
dataset, a DataFrame, or anything resembling a raw time series -- if a
future contributor is tempted to add one to give the AI "more context",
that should be treated as a design regression, not a feature.

``AIHypothesisPayload`` mirrors
:class:`~perf_doctor.diagnosis.hypothesis.Hypothesis` minus the fields
perf-doctor fills in itself (``generated_at``, ``status``, ``produced_by``)
-- reusing the same sub-models (``AlternativeHypothesis``,
``RecommendedExperiment``, ``ConfidenceLevel``) means the AI is held to
exactly the same structural contract as the rule engine, not a looser one.

Limitations
-----------
Pydantic validation enforces *shape* (required fields, literal enums,
numeric ranges). It does not by itself enforce that referenced components
or evidence categories are real -- that is a separate, explicit step (see
``perf_doctor.ai.grounding``) run after schema validation succeeds.
"""

from __future__ import annotations

from pydantic import BaseModel, Field

from perf_doctor.config.models import ArchitectureContext
from perf_doctor.diagnosis.hypothesis import (
    AlternativeHypothesis,
    ConfidenceLevel,
    DiagnosisResult,
    RecommendedExperiment,
)
from perf_doctor.evidence.model import EvidenceBundle


class AIAnalysisRequest(BaseModel):
    evidence: EvidenceBundle
    deterministic_diagnosis: DiagnosisResult
    architecture: ArchitectureContext
    max_output_tokens: int = 1500


class AIHypothesisPayload(BaseModel):
    """The structured shape an AI provider must return. Validated with
    Pydantic (schema) and then with
    :func:`perf_doctor.ai.grounding.validate_grounding` (facts)."""

    component: str | None = None
    primary_hypothesis: str
    rationale: str
    supporting_evidence_categories: list[str] = Field(default_factory=list)
    contradictory_or_missing_evidence: list[str] = Field(default_factory=list)
    alternative_hypotheses: list[AlternativeHypothesis] = Field(default_factory=list)
    confidence: ConfidenceLevel
    confidence_score: float = Field(ge=0.0, le=1.0)
    recommended_experiment: RecommendedExperiment
