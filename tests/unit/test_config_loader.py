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
