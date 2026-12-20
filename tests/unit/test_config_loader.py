from __future__ import annotations

import os

import pytest

from perf_doctor.config.loader import ConfigError, load_config

EXAMPLES_DIR = os.path.join(os.path.dirname(__file__), "..", "..", "examples", "configs")


def test_loads_minimal_config() -> None:
    path = os.path.join(EXAMPLES_DIR, "minimal.yaml")
    config = load_config(path)
    assert config.project_name == "example-checkout-service"
    assert config.load_test.format == "locust_csv"
    assert config.prometheus is not None
    assert "cpu_utilization" in config.prometheus.queries
    assert config.architecture.component_names() == {"checkout_service"}


def test_missing_file_raises() -> None:
    with pytest.raises(ConfigError):
        load_config("/nonexistent/path.yaml")


def test_env_var_substitution(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("PD_TEST_PROM_URL", "http://prom.internal:9090")
    cfg_path = tmp_path / "cfg.yaml"
    cfg_path.write_text(
        """
project_name: env-test
load_test:
  format: k6_json
  path: ./results.json
prometheus:
  base_url: ${PD_TEST_PROM_URL}
"""
    )
    config = load_config(cfg_path)
    assert config.prometheus.base_url == "http://prom.internal:9090"


def test_loads_full_example_config() -> None:
    path = os.path.join(EXAMPLES_DIR, "full.yaml")
    config = load_config(path)
    assert config.project_name == "checkout-service"
    assert config.ai.provider == "openai_compatible"
    db_pool = config.architecture.get("db_pool")
    assert db_pool is not None
    assert db_pool.metric_capacities["db_pool_active_connections"] == 50
    assert config.analysis.saturation.sustained_fraction == 0.6


def test_unqueried_architecture_metrics_detected() -> None:
    from perf_doctor.config.models import (
        AppConfig,
        ArchitectureComponent,
        ArchitectureContext,
        LoadTestSourceConfig,
        PrometheusSourceConfig,
    )

    config = AppConfig(
        project_name="t",
        load_test=LoadTestSourceConfig(format="locust_csv", path="x.csv"),
        prometheus=PrometheusSourceConfig(
            base_url="http://localhost:9090", queries={"cpu_utilization": "avg(cpu)"}
        ),
        architecture=ArchitectureContext(
            components=[
                ArchitectureComponent(name="app", kind="application", metrics=["cpu_utilization"]),
                ArchitectureComponent(
                    name="db_pool", kind="connection_pool", metrics=["db_pool_active_connections"]
                ),
            ]
        ),
    )
    assert config.unqueried_architecture_metrics() == ["db_pool_active_connections"]


def test_unqueried_architecture_metrics_empty_when_all_queried() -> None:
    from perf_doctor.config.models import (
        AppConfig,
        ArchitectureComponent,
        ArchitectureContext,
        LoadTestSourceConfig,
        PrometheusSourceConfig,
    )

    config = AppConfig(
        project_name="t",
        load_test=LoadTestSourceConfig(format="locust_csv", path="x.csv"),
        prometheus=PrometheusSourceConfig(
            base_url="http://localhost:9090", queries={"cpu_utilization": "avg(cpu)"}
        ),
        architecture=ArchitectureContext(
            components=[
                ArchitectureComponent(name="app", kind="application", metrics=["cpu_utilization"]),
            ]
        ),
    )
    assert config.unqueried_architecture_metrics() == []


def test_unqueried_architecture_metrics_without_prometheus_lists_all() -> None:
    from perf_doctor.config.models import (
        AppConfig,
        ArchitectureComponent,
        ArchitectureContext,
        LoadTestSourceConfig,
    )

    config = AppConfig(
        project_name="t",
        load_test=LoadTestSourceConfig(format="locust_csv", path="x.csv"),
        architecture=ArchitectureContext(
            components=[
                ArchitectureComponent(name="app", kind="application", metrics=["cpu_utilization"]),
            ]
        ),
    )
    assert config.unqueried_architecture_metrics() == ["cpu_utilization"]


def test_resampling_config_rejects_non_positive_frequency() -> None:
    from pydantic import ValidationError

    from perf_doctor.config.models import ResamplingConfig

    with pytest.raises(ValidationError):
        ResamplingConfig(frequency_seconds=0)
    with pytest.raises(ValidationError):
        ResamplingConfig(frequency_seconds=-5)


def test_resampling_config_rejects_negative_interpolation_limit() -> None:
    from pydantic import ValidationError

    from perf_doctor.config.models import ResamplingConfig

    with pytest.raises(ValidationError):
        ResamplingConfig(interpolation_limit=-1)


def test_prometheus_config_rejects_non_positive_step_and_timeout() -> None:
    from pydantic import ValidationError

    from perf_doctor.config.models import PrometheusSourceConfig

    with pytest.raises(ValidationError):
        PrometheusSourceConfig(base_url="http://localhost:9090", step_seconds=0)
    with pytest.raises(ValidationError):
        PrometheusSourceConfig(base_url="http://localhost:9090", timeout_seconds=-1)


def test_k6_bucket_seconds_is_configurable_and_validated(tmp_path) -> None:
    cfg_path = tmp_path / "k6.yaml"
    cfg_path.write_text(
        """
project_name: bucket-test
load_test:
  format: k6_json
  path: ./results.json
  bucket_seconds: 5
"""
    )
    assert load_config(cfg_path).load_test.bucket_seconds == 5

    cfg_path.write_text(
        """
project_name: bucket-test
load_test:
  format: k6_json
  path: ./results.json
"""
    )
    assert load_config(cfg_path).load_test.bucket_seconds == 1

    cfg_path.write_text(
        """
project_name: bucket-test
load_test:
  format: k6_json
  path: ./results.json
  bucket_seconds: 0
"""
    )
    with pytest.raises(ConfigError):
        load_config(cfg_path)
