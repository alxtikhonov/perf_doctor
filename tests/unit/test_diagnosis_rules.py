from __future__ import annotations

from datetime import UTC, datetime

from perf_doctor.config.models import AnalysisThresholds, ArchitectureComponent, ArchitectureContext
from perf_doctor.diagnosis.rules import diagnose
from perf_doctor.evidence.model import EvidenceBundle, EvidenceItem


def _bundle(
    items: list[EvidenceItem], components_without_saturation: list[str] | None = None
) -> EvidenceBundle:
    now = datetime(2024, 1, 1, tzinfo=UTC)
    return EvidenceBundle(
        generated_at=now,
        load_level_source="active_users",
        window_start=now,
        window_end=now,
        items=items,
        components_without_saturation=components_without_saturation or [],
    )


def _architecture(*names_and_kinds: tuple[str, str]) -> ArchitectureContext:
    return ArchitectureContext(
        components=[
            ArchitectureComponent(name=n, kind=k, metrics=[f"{n}_metric"])
            for n, k in names_and_kinds
        ]
    )


def test_db_pool_exhaustion_promoted_with_enough_signals() -> None:
    architecture = _architecture(("db_pool", "connection_pool"), ("app_service", "application"))
    items = [
        EvidenceItem(category="throughput_plateau", confidence=0.9, description="d"),
        EvidenceItem(category="latency_inflection", confidence=0.9, description="d"),
        EvidenceItem(
            category="saturation",
            component="db_pool",
            metric="db_pool_active_connections",
            confidence=0.9,
            description="d",
        ),
        EvidenceItem(
            category="wait_time_growth",
            component="db_pool",
            metric="db_pool_wait_ms",
            confidence=0.8,
            description="d",
        ),
        EvidenceItem(
            category="strong_correlation",
            component="db_pool",
            metric="db_pool_wait_ms",
            confidence=0.8,
            description="d",
        ),
    ]
    bundle = _bundle(items, components_without_saturation=["app_service"])
    result = diagnose(bundle, architecture, AnalysisThresholds())

    assert not result.is_inconclusive
    assert result.primary is not None
    assert result.primary.component == "db_pool"
    assert "connection pool" in result.primary.primary_hypothesis.lower()
    assert result.primary.confidence in ("medium", "high")


def test_cpu_saturation_promoted() -> None:
    architecture = _architecture(("app_service", "application"))
    items = [
        EvidenceItem(category="throughput_plateau", confidence=0.9, description="d"),
        EvidenceItem(category="latency_inflection", confidence=0.9, description="d"),
        EvidenceItem(
            category="saturation",
            component="app_service",
            metric="cpu_utilization",
            confidence=0.9,
            description="d",
        ),
    ]
    bundle = _bundle(items)
    result = diagnose(bundle, architecture, AnalysisThresholds())
    assert not result.is_inconclusive
    assert result.primary.component == "app_service"
    assert "cpu" in result.primary.primary_hypothesis.lower()


def test_kafka_consumer_saturation_promoted() -> None:
    architecture = _architecture(("order_consumer", "queue_consumer"))
    items = [
        EvidenceItem(category="throughput_plateau", confidence=0.9, description="d"),
        EvidenceItem(
            category="queue_growth",
            component="order_consumer",
            metric="kafka_consumer_lag",
            confidence=0.9,
            description="d",
        ),
        EvidenceItem(
            category="strong_correlation",
            component="order_consumer",
            metric="kafka_consumer_lag",
            confidence=0.7,
            description="d",
        ),
    ]
    bundle = _bundle(items)
    result = diagnose(bundle, architecture, AnalysisThresholds())
    assert not result.is_inconclusive
    assert result.primary.component == "order_consumer"
    assert "consumer" in result.primary.primary_hypothesis.lower()


def test_slow_downstream_dependency_promoted() -> None:
    architecture = _architecture(
        ("payments_api", "downstream_dependency"), ("checkout_service", "application")
    )
    items = [
        EvidenceItem(category="throughput_plateau", confidence=0.9, description="d"),
        EvidenceItem(category="latency_inflection", confidence=0.9, description="d"),
        EvidenceItem(
            category="wait_time_growth",
            component="payments_api",
            metric="payments_api_wait_ms",
            confidence=0.85,
            description="d",
        ),
        EvidenceItem(
            category="strong_correlation",
            component="payments_api",
            metric="payments_api_wait_ms",
            confidence=0.8,
            description="d",
        ),
    ]
    bundle = _bundle(items, components_without_saturation=["checkout_service"])
    result = diagnose(bundle, architecture, AnalysisThresholds())
    assert not result.is_inconclusive
    assert result.primary.component == "payments_api"
    assert "downstream" in result.primary.primary_hypothesis.lower()


def test_saturation_alone_is_not_promoted() -> None:
    """A single high-utilization reading must never be sufficient on its own."""
    architecture = _architecture(("db_pool", "connection_pool"))
    items = [
        EvidenceItem(
            category="saturation",
            component="db_pool",
            metric="db_pool_active_connections",
            confidence=0.9,
            description="d",
        ),
    ]
    bundle = _bundle(items)
    result = diagnose(bundle, architecture, AnalysisThresholds())
    assert result.is_inconclusive


def test_no_evidence_is_inconclusive() -> None:
    architecture = _architecture(("app_service", "application"))
    bundle = _bundle([])
    result = diagnose(bundle, architecture, AnalysisThresholds())
    assert result.is_inconclusive
    assert result.primary.confidence == "low"
    assert result.primary.component is None


def test_every_hypothesis_has_a_recommended_experiment_with_required_fields() -> None:
    architecture = _architecture(("app_service", "application"))
    items = [
        EvidenceItem(category="throughput_plateau", confidence=0.9, description="d"),
        EvidenceItem(category="latency_inflection", confidence=0.9, description="d"),
        EvidenceItem(
            category="saturation",
            component="app_service",
            metric="cpu_utilization",
            confidence=0.9,
            description="d",
        ),
    ]
    result = diagnose(_bundle(items), architecture, AnalysisThresholds())
    hypothesis = result.primary
    experiment = hypothesis.recommended_experiment
    assert experiment.description
    assert experiment.variables_to_keep_constant
    assert experiment.metrics_to_observe
    assert experiment.expected_result_if_correct
    assert experiment.expected_result_if_wrong
    assert hypothesis.status == "hypothesis"
