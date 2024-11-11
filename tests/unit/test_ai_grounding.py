from __future__ import annotations

from datetime import UTC, datetime

import pytest

from perf_doctor.ai.errors import UngroundedAIOutputError
from perf_doctor.ai.grounding import validate_grounding
from perf_doctor.ai.schema import AIHypothesisPayload
from perf_doctor.config.models import ArchitectureComponent, ArchitectureContext
from perf_doctor.diagnosis.hypothesis import RecommendedExperiment
from perf_doctor.evidence.model import EvidenceBundle, EvidenceItem


def _experiment() -> RecommendedExperiment:
    return RecommendedExperiment(
        description="d",
        expected_result_if_correct="a",
        expected_result_if_wrong="b",
    )


def _bundle(items, components_without_saturation=None) -> EvidenceBundle:
    now = datetime(2024, 1, 1, tzinfo=UTC)
    return EvidenceBundle(
        generated_at=now,
        load_level_source="active_users",
        window_start=now,
        window_end=now,
        items=items,
        components_without_saturation=components_without_saturation or [],
    )


def _architecture() -> ArchitectureContext:
    return ArchitectureContext(
        components=[
            ArchitectureComponent(
                name="db_pool", kind="connection_pool", metrics=["db_pool_active_connections"]
            ),
            ArchitectureComponent(
                name="app_service", kind="application", metrics=["cpu_utilization"]
            ),
        ]
    )


def test_valid_payload_passes() -> None:
    evidence = _bundle(
        [
            EvidenceItem(category="throughput_plateau", confidence=0.9, description="d"),
            EvidenceItem(
                category="saturation",
                component="db_pool",
                metric="db_pool_active_connections",
                confidence=0.9,
                description="d",
            ),
        ]
    )
    payload = AIHypothesisPayload(
        component="db_pool",
        primary_hypothesis="x",
        rationale="y",
        supporting_evidence_categories=["throughput_plateau", "saturation"],
        confidence="high",
        confidence_score=0.8,
        recommended_experiment=_experiment(),
    )
    validate_grounding(payload, evidence, _architecture())  # should not raise


def test_rejects_unknown_component() -> None:
    evidence = _bundle([])
    payload = AIHypothesisPayload(
        component="cache_layer",  # not declared anywhere
        primary_hypothesis="x",
        rationale="y",
        confidence="low",
        confidence_score=0.3,
        recommended_experiment=_experiment(),
    )
    with pytest.raises(UngroundedAIOutputError, match="cache_layer"):
        validate_grounding(payload, evidence, _architecture())


def test_rejects_fabricated_saturation_claim() -> None:
    evidence = _bundle([])  # no evidence at all
    payload = AIHypothesisPayload(
        component="db_pool",
        primary_hypothesis="x",
        rationale="y",
        supporting_evidence_categories=["saturation"],
        confidence="high",
        confidence_score=0.9,
        recommended_experiment=_experiment(),
    )
    with pytest.raises(UngroundedAIOutputError, match="saturation"):
        validate_grounding(payload, evidence, _architecture())


def test_rejects_saturation_claim_for_wrong_component() -> None:
    evidence = _bundle(
        [
            EvidenceItem(
                category="saturation",
                component="app_service",
                metric="cpu_utilization",
                confidence=0.9,
                description="d",
            ),
        ]
    )
    payload = AIHypothesisPayload(
        component="db_pool",  # saturation evidence exists, but for app_service, not db_pool
        primary_hypothesis="x",
        rationale="y",
        supporting_evidence_categories=["saturation"],
        confidence="high",
        confidence_score=0.9,
        recommended_experiment=_experiment(),
    )
    with pytest.raises(UngroundedAIOutputError):
        validate_grounding(payload, evidence, _architecture())


def test_rejects_fabricated_absence_of_saturation() -> None:
    evidence = _bundle([], components_without_saturation=[])
    payload = AIHypothesisPayload(
        component="db_pool",
        primary_hypothesis="x",
        rationale="y",
        supporting_evidence_categories=["absence_of_saturation"],
        confidence="medium",
        confidence_score=0.5,
        recommended_experiment=_experiment(),
    )
    with pytest.raises(UngroundedAIOutputError, match="absence_of_saturation"):
        validate_grounding(payload, evidence, _architecture())


def test_null_component_is_always_allowed() -> None:
    evidence = _bundle(
        [EvidenceItem(category="throughput_plateau", confidence=0.9, description="d")]
    )
    payload = AIHypothesisPayload(
        component=None,
        primary_hypothesis="x",
        rationale="y",
        supporting_evidence_categories=["throughput_plateau"],
        confidence="low",
        confidence_score=0.2,
        recommended_experiment=_experiment(),
    )
    validate_grounding(payload, evidence, _architecture())  # should not raise
