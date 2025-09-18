"""Round-trip serialization tests for the Hypothesis/DiagnosisResult
models. These matter more than usual here because experiments are
persisted as JSON and later reloaded (perf_doctor.experiment.store) --
a model that serializes but doesn't deserialize cleanly would silently
corrupt stored experiments.
"""

from __future__ import annotations

from datetime import datetime, timezone

from perf_doctor.diagnosis.hypothesis import (
    AlternativeHypothesis,
    DiagnosisResult,
    Hypothesis,
    RecommendedExperiment,
)


def _hypothesis() -> Hypothesis:
    return Hypothesis(
        generated_at=datetime(2024, 1, 1, tzinfo=timezone.utc),
        component="db_pool",
        primary_hypothesis="pool exhaustion",
        rationale="evidence converges",
        supporting_evidence_categories=["throughput_plateau", "saturation"],
        contradictory_or_missing_evidence=["no queue_growth observed"],
        alternative_hypotheses=[
            AlternativeHypothesis(label="cpu bound", rationale="also scored", confidence="low")
        ],
        confidence="high",
        confidence_score=0.87,
        recommended_experiment=RecommendedExperiment(
            description="increase pool size",
            variables_to_keep_constant=["load profile"],
            metrics_to_observe=["db_pool_active_connections"],
            expected_result_if_correct="throughput rises",
            expected_result_if_wrong="throughput unchanged",
        ),
    )


def test_hypothesis_json_round_trip() -> None:
    original = _hypothesis()
    dumped = original.model_dump_json()
    restored = Hypothesis.model_validate_json(dumped)
    assert restored == original


def test_diagnosis_result_json_round_trip() -> None:
    original = DiagnosisResult(
        generated_at=datetime(2024, 1, 1, tzinfo=timezone.utc), hypotheses=[_hypothesis()]
    )
    dumped = original.model_dump_json()
    restored = DiagnosisResult.model_validate_json(dumped)
    assert restored == original
    assert restored.primary is not None
    assert restored.primary.component == "db_pool"


def test_hypothesis_status_defaults_to_hypothesis() -> None:
    h = _hypothesis()
    assert h.status == "hypothesis"


def test_hypothesis_model_copy_for_status_transition() -> None:
    """This is exactly the pattern perf_doctor.experiment.compare uses to
    move a hypothesis from 'hypothesis' to 'validated'/'refuted'."""
    original = _hypothesis()
    updated = original.model_copy(update={"status": "validated"})
    assert updated.status == "validated"
    assert original.status == "hypothesis"  # original untouched
    assert updated.component == original.component
