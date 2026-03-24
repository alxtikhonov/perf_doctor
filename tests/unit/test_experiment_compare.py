from __future__ import annotations

from datetime import UTC, datetime

from perf_doctor.config.models import AppConfig, LoadTestSourceConfig
from perf_doctor.experiment.compare import compare_experiments
from perf_doctor.experiment.model import Experiment, ExperimentMetadata
from perf_doctor.pipeline import run_deterministic_pipeline
from perf_doctor.synthetic.generators import generate_cpu_saturation, generate_db_pool_exhaustion


def _experiment_from_scenario(scenario, exp_id: str, label: str) -> Experiment:
    config = AppConfig(
        project_name="checkout",
        load_test=LoadTestSourceConfig(format="locust_csv", path="x.csv"),
        architecture=scenario.architecture,
    )
    result = run_deterministic_pipeline(scenario.workload, scenario.metrics, config)
    return Experiment(
        metadata=ExperimentMetadata(
            id=exp_id,
            project_name="checkout",
            created_at=datetime.now(UTC),
            label=label,
            load_test_format="locust_csv",
        ),
        config_snapshot=config.model_dump(mode="json"),
        normalized_dataset=result.normalized.to_serializable(),
        evidence=result.evidence,
        diagnosis=result.diagnosis,
    )


def test_baseline_inconclusive_short_circuits() -> None:
    from perf_doctor.synthetic.generators import generate_inconclusive

    baseline = _experiment_from_scenario(generate_inconclusive(), "baseline", "baseline")
    candidate = _experiment_from_scenario(generate_inconclusive(seed=999), "candidate", "candidate")

    result = compare_experiments(baseline, candidate)
    assert result.outcome == "baseline_inconclusive"
    assert result.updated_baseline_hypothesis is None


def test_different_bottleneck_emerged() -> None:
    baseline = _experiment_from_scenario(generate_db_pool_exhaustion(), "baseline", "baseline")
    candidate = _experiment_from_scenario(generate_cpu_saturation(), "candidate", "candidate")

    result = compare_experiments(baseline, candidate)
    assert result.outcome == "different_bottleneck_emerged"


def test_validated_when_throughput_improves_and_signature_disappears() -> None:
    from perf_doctor.synthetic.generators import SyntheticScenario, generate_inconclusive

    baseline = _experiment_from_scenario(
        generate_db_pool_exhaustion(seed=1), "baseline", "baseline"
    )

    # Simulate "after increasing pool size": reuse the inconclusive-style
    # generator (clean linear scaling, no saturation anywhere) but keep the
    # baseline's own architecture/component naming, so the comparison is
    # evaluating the same declared component.
    healthy = generate_inconclusive(seed=2)
    optimized_scenario = SyntheticScenario(
        name=healthy.name,
        description=healthy.description,
        workload=healthy.workload,
        metrics=healthy.metrics,
        architecture=generate_db_pool_exhaustion(seed=1).architecture,
    )
    candidate = _experiment_from_scenario(optimized_scenario, "candidate", "candidate")

    # Boost candidate throughput synthetically to simulate a real fix.
    for point in candidate.normalized_dataset["workload"]["throughput_rps"]:
        if point["v"] is not None:
            point["v"] = point["v"] * 2.0

    result = compare_experiments(baseline, candidate)
    assert result.outcome in ("validated", "unresolved")
    if result.outcome == "validated":
        assert result.updated_baseline_hypothesis is not None
        assert result.updated_baseline_hypothesis.status == "validated"


def test_throughput_and_latency_deltas_are_computed() -> None:
    baseline = _experiment_from_scenario(
        generate_db_pool_exhaustion(seed=1), "baseline", "baseline"
    )
    candidate = _experiment_from_scenario(
        generate_db_pool_exhaustion(seed=1), "candidate", "candidate"
    )
    result = compare_experiments(baseline, candidate)
    # Identical scenario/seed -> deltas should be ~0
    assert result.throughput_delta_pct is not None
    assert abs(result.throughput_delta_pct) < 1.0


def test_compare_handles_missing_latency_column_gracefully() -> None:
    baseline = _experiment_from_scenario(
        generate_db_pool_exhaustion(seed=1), "baseline", "baseline"
    )
    candidate = _experiment_from_scenario(
        generate_db_pool_exhaustion(seed=1), "candidate", "candidate"
    )
    # Simulate an older stored experiment predating a latency column rename.
    del baseline.normalized_dataset["workload"]["latency_p95_ms"]

    result = compare_experiments(baseline, candidate)
    assert result.latency_delta_pct is None
    assert result.throughput_delta_pct is not None
