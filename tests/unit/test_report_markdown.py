from __future__ import annotations

from perf_doctor.config.models import AppConfig, LoadTestSourceConfig
from perf_doctor.experiment.model import Experiment, ExperimentMetadata
from perf_doctor.pipeline import run_deterministic_pipeline
from perf_doctor.report.markdown import render_report, render_report_for_experiment
from perf_doctor.synthetic.generators import generate_db_pool_exhaustion, generate_inconclusive

from datetime import datetime, timezone


def _experiment_for(scenario, ai_hypothesis=None) -> Experiment:
    config = AppConfig(
        project_name="checkout",
        load_test=LoadTestSourceConfig(format="locust_csv", path="x.csv"),
        architecture=scenario.architecture,
    )
    result = run_deterministic_pipeline(scenario.workload, scenario.metrics, config)
    return Experiment(
        metadata=ExperimentMetadata(
            id="20240101T000000-baseline",
            project_name="checkout",
            created_at=datetime.now(timezone.utc),
            label="baseline",
            load_test_format="locust_csv",
            ai_enabled=ai_hypothesis is not None,
        ),
        config_snapshot=config.model_dump(mode="json"),
        normalized_dataset=result.normalized.to_serializable(),
        evidence=result.evidence,
        diagnosis=result.diagnosis,
        ai_hypothesis=ai_hypothesis,
    )


def test_report_contains_primary_hypothesis_and_experiment() -> None:
    experiment = _experiment_for(generate_db_pool_exhaustion())
    report = render_report_for_experiment(experiment)

    assert "# perf-doctor report: checkout" in report
    assert "db_pool" in report
    assert "## Primary hypothesis" in report
    assert "## Recommended next experiment" in report
    assert "## Supporting evidence" in report
    assert "hypothesis, not a confirmed root cause" in report


def test_report_for_inconclusive_scenario_is_honest() -> None:
    experiment = _experiment_for(generate_inconclusive())
    report = render_report_for_experiment(experiment)
    assert "No component shows sufficient independent evidence" in report


def test_report_shows_ai_comparison_when_ai_used() -> None:
    scenario = generate_db_pool_exhaustion()
    config = AppConfig(
        project_name="checkout",
        load_test=LoadTestSourceConfig(format="locust_csv", path="x.csv"),
        architecture=scenario.architecture,
    )
    result = run_deterministic_pipeline(scenario.workload, scenario.metrics, config)
    ai_hypothesis = result.diagnosis.primary.model_copy(update={"produced_by": "ai"})

    experiment = _experiment_for(scenario, ai_hypothesis=ai_hypothesis)
    report = render_report_for_experiment(experiment)

    assert "## Deterministic vs. AI-refined hypothesis" in report
    assert "AI-refined" in report


def test_render_report_handles_missing_hypothesis_gracefully() -> None:
    from perf_doctor.evidence.model import EvidenceBundle

    now = __import__("datetime").datetime.now(__import__("datetime").timezone.utc)
    evidence = EvidenceBundle(
        generated_at=now, load_level_source="active_users", window_start=now, window_end=now
    )
    report = render_report(
        project_name="empty-project",
        experiment_id="exp-1",
        evidence=evidence,
        rule_engine_hypothesis=None,
        ai_hypothesis=None,
    )
    assert "empty-project" in report
    assert "No component shows sufficient independent evidence" in report
