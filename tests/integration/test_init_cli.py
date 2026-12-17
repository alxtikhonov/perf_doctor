"""CLI tests for `perf-doctor init`."""

from __future__ import annotations

from pathlib import Path

from typer.testing import CliRunner

from perf_doctor.cli.main import app
from perf_doctor.config.loader import load_config

runner = CliRunner()


def test_init_writes_a_valid_starter_config(tmp_path: Path) -> None:
    target = tmp_path / "perf-doctor.yaml"

    result = runner.invoke(app, ["init", str(target)])

    assert result.exit_code == 0, result.output
    assert target.exists()
    config = load_config(target)  # validates through the real config loader
    assert config.project_name == "my-service"
    assert config.load_test is not None
    assert config.load_test.format == "locust_csv"
    assert config.architecture.component_names() == {"my_service"}


def test_init_refuses_to_overwrite_without_force(tmp_path: Path) -> None:
    target = tmp_path / "perf-doctor.yaml"
    target.write_text("project_name: custom\n", encoding="utf-8")

    result = runner.invoke(app, ["init", str(target)])

    assert result.exit_code == 1
    assert target.read_text(encoding="utf-8") == "project_name: custom\n"


def test_init_force_overwrites_existing_file(tmp_path: Path) -> None:
    target = tmp_path / "perf-doctor.yaml"
    target.write_text("project_name: custom\n", encoding="utf-8")

    result = runner.invoke(app, ["init", str(target), "--force"])

    assert result.exit_code == 0, result.output
    assert load_config(target).project_name == "my-service"
