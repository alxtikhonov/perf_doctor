"""End-to-end tests: for each of the five required synthetic scenarios,
run the full deterministic pipeline (normalize -> analyze -> evidence ->
diagnose) with zero AI involvement, and assert the rule engine identifies
the expected component and evidence signature. These are the tests that
prove perf-doctor's core value proposition works without an LLM.
"""

from __future__ import annotations

import pytest

from perf_doctor.config.models import AppConfig, LoadTestSourceConfig
from perf_doctor.pipeline import run_deterministic_pipeline
from perf_doctor.synthetic.generators import (
    generate_cpu_saturation,
    generate_db_pool_exhaustion,
    generate_inconclusive,
    generate_kafka_consumer_saturation,
    generate_slow_downstream_dependency,
)


def _run(scenario):
    config = AppConfig(
        project_name="synthetic-test",
        load_test=LoadTestSourceConfig(format="locust_csv", path="unused.csv"),
        architecture=scenario.architecture,
    )
    return run_deterministic_pipeline(scenario.workload, scenario.metrics, config)


def test_db_pool_exhaustion_scenario() -> None:
    scenario = generate_db_pool_exhaustion()
    result = _run(scenario)

    assert result.analysis.plateau_signals[0].detected is True
    assert any(s.detected for s in result.analysis.inflection_signals)
    saturation_by_metric = {s.metric: s for s in result.analysis.saturation_signals}
    assert saturation_by_metric["db_pool_active_connections"].detected is True
    assert saturation_by_metric["cpu_utilization"].detected is False

    assert result.diagnosis.is_inconclusive is False
    assert result.diagnosis.primary.component == "db_pool"
    assert result.diagnosis.primary.confidence in ("medium", "high")


def test_cpu_saturation_scenario() -> None:
    scenario = generate_cpu_saturation()
    result = _run(scenario)

    saturation_by_metric = {s.metric: s for s in result.analysis.saturation_signals}
    assert saturation_by_metric["cpu_utilization"].detected is True
    assert saturation_by_metric["db_pool_active_connections"].detected is False

    assert result.diagnosis.is_inconclusive is False
    assert result.diagnosis.primary.component == "checkout_service"


def test_kafka_consumer_saturation_scenario() -> None:
    scenario = generate_kafka_consumer_saturation()
    result = _run(scenario)

    trend_by_metric = {s.metric: s for s in result.analysis.trend_signals}
    assert trend_by_metric["kafka_consumer_lag"].detected is True
    assert trend_by_metric["kafka_consumer_lag"].direction == "increasing"

    assert result.diagnosis.is_inconclusive is False
    assert result.diagnosis.primary.component == "order_events_consumer"


def test_slow_downstream_dependency_scenario() -> None:
    scenario = generate_slow_downstream_dependency()
    result = _run(scenario)

    trend_by_metric = {s.metric: s for s in result.analysis.trend_signals}
    assert trend_by_metric["payments_api_wait_time_ms"].detected is True

    correlation_items = [
        s for s in result.analysis.correlation_signals if s.x_metric == "payments_api_wait_time_ms"
    ]
    assert correlation_items and correlation_items[0].detected is True

    assert result.diagnosis.is_inconclusive is False
    assert result.diagnosis.primary.component == "payments_api"


def test_inconclusive_scenario_does_not_force_a_bottleneck() -> None:
    scenario = generate_inconclusive()
    result = _run(scenario)

    assert result.analysis.plateau_signals[0].detected is False
    assert all(not s.detected for s in result.analysis.saturation_signals)

    assert result.diagnosis.is_inconclusive is True
    assert result.diagnosis.primary.component is None
    assert result.diagnosis.primary.confidence == "low"


@pytest.mark.parametrize(
    "generator",
    [
        generate_db_pool_exhaustion,
        generate_cpu_saturation,
        generate_kafka_consumer_saturation,
        generate_slow_downstream_dependency,
        generate_inconclusive,
    ],
)
def test_every_hypothesis_is_labeled_as_hypothesis_not_fact(generator) -> None:
    """No scenario, however strong its evidence, should ever be reported
    as anything other than a hypothesis pending experimental validation."""
    scenario = generator()
    result = _run(scenario)
    for hypothesis in result.diagnosis.hypotheses:
        assert hypothesis.status == "hypothesis"


def test_generators_are_deterministic() -> None:
    a = generate_db_pool_exhaustion(seed=42)
    b = generate_db_pool_exhaustion(seed=42)
    assert [p.value for p in a.workload.throughput_rps.points] == [
        p.value for p in b.workload.throughput_rps.points
    ]
