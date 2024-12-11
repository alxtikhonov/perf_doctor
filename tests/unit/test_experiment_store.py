from __future__ import annotations

from datetime import datetime, timezone

from perf_doctor.config.models import AppConfig, LoadTestSourceConfig
from perf_doctor.experiment.model import Experiment, ExperimentMetadata
from perf_doctor.experiment.store import ExperimentNotFoundError, ExperimentStore, generate_experiment_id
from perf_doctor.pipeline import run_deterministic_pipeline
from perf_doctor.synthetic.generators import generate_db_pool_exhaustion

import pytest


def _build_experiment(exp_id: str, label: str = "baseline") -> Experiment:
    scenario = generate_db_pool_exhaustion()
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
            created_at=datetime.now(timezone.utc),
            label=label,
            load_test_format="locust_csv",
        ),
        config_snapshot=config.model_dump(mode="json"),
        normalized_dataset=result.normalized.to_serializable(),
        evidence=result.evidence,
        diagnosis=result.diagnosis,
        report_markdown="# Report\n\nSomething happened.",
    )


def test_generate_experiment_id_is_slugified() -> None:
    created = datetime(2024, 3, 1, 10, 30, 0, tzinfo=timezone.utc)
    exp_id = generate_experiment_id("Checkout Service!!", "Baseline Run #1", created_at=created)
    assert exp_id.startswith("20240301T103000-")
    assert " " not in exp_id
    assert "!" not in exp_id
    assert "#" not in exp_id


def test_save_and_load_round_trip(tmp_path) -> None:
    store = ExperimentStore(tmp_path)
    exp_id = "20240101T000000-baseline"
    experiment = _build_experiment(exp_id)

    saved_path = store.save(experiment)
    assert saved_path.exists()
    assert (saved_path / "manifest.json").exists()
    assert (saved_path / "dataset.json").exists()
    assert (saved_path / "report.md").exists()

    loaded = store.load(exp_id)
    assert loaded.metadata.id == exp_id
    assert loaded.diagnosis.primary.component == "db_pool"
    assert loaded.report_markdown == "# Report\n\nSomething happened."
    assert loaded.normalized_dataset["frequency_seconds"] > 0


def test_load_missing_experiment_raises(tmp_path) -> None:
    store = ExperimentStore(tmp_path)
    with pytest.raises(ExperimentNotFoundError):
        store.load("does-not-exist")


def test_list_returns_summaries_sorted_newest_first(tmp_path) -> None:
    store = ExperimentStore(tmp_path)
    older = _build_experiment("20240101T000000-first", label="first")
    newer = _build_experiment("20240201T000000-second", label="second")
    store.save(older)
    store.save(newer)

    summaries = store.list()
    assert [s.id for s in summaries] == ["20240201T000000-second", "20240101T000000-first"]
    assert summaries[0].primary_component == "db_pool"


def test_list_on_empty_directory_returns_empty(tmp_path) -> None:
    store = ExperimentStore(tmp_path / "does_not_exist_yet")
    assert store.list() == []
