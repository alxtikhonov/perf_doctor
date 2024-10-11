from __future__ import annotations

from datetime import datetime, timezone

from perf_doctor.ai.null_provider import NullAIProvider
from perf_doctor.ai.schema import AIAnalysisRequest
from perf_doctor.config.models import ArchitectureContext
from perf_doctor.diagnosis.hypothesis import DiagnosisResult, Hypothesis, RecommendedExperiment
from perf_doctor.evidence.model import EvidenceBundle


def _deterministic_diagnosis() -> DiagnosisResult:
    now = datetime(2024, 1, 1, tzinfo=timezone.utc)
    hypothesis = Hypothesis(
        generated_at=now,
        component="db_pool",
        primary_hypothesis="pool exhaustion",
        rationale="r",
        confidence="high",
        confidence_score=0.9,
        recommended_experiment=RecommendedExperiment(
            description="d", expected_result_if_correct="a", expected_result_if_wrong="b"
        ),
        produced_by="rule_engine",
    )
    return DiagnosisResult(generated_at=now, hypotheses=[hypothesis])


def test_null_provider_passes_through_deterministic_primary() -> None:
    now = datetime(2024, 1, 1, tzinfo=timezone.utc)
    diagnosis = _deterministic_diagnosis()
    request = AIAnalysisRequest(
        evidence=EvidenceBundle(
            generated_at=now, load_level_source="active_users", window_start=now, window_end=now
        ),
        deterministic_diagnosis=diagnosis,
        architecture=ArchitectureContext(),
    )
    result = NullAIProvider().generate_hypothesis(request)
    assert result is diagnosis.primary
    assert result.produced_by == "rule_engine"
    assert result.component == "db_pool"
