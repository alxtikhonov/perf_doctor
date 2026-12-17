"""CLI integration tests using Typer's CliRunner. These exercise the actual
command wiring (argument parsing, exit codes, file I/O) rather than the
underlying library functions, which are already covered by unit tests.
"""

from __future__ import annotations

import csv
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import yaml
from typer.testing import CliRunner

from perf_doctor.cli.main import app

runner = CliRunner()


def _write_locust_csv(path: Path, n: int = 40) -> None:
    header = [
        "Timestamp",
        "User Count",
        "Type",
        "Name",
        "Requests/s",
        "Failures/s",
        "50%",
        "90%",
        "95%",
        "99%",
    ]
    start = datetime(2024, 1, 1, tzinfo=UTC)
    rows = [header]
    for i in range(n):
        ts = int((start + timedelta(seconds=i * 10)).timestamp())
        users = 5 + i * 5
        rps = min(100, users * 0.8)
        rows.append([ts, users, "", "Aggregated", rps, 0.0, 40, 80, 100, 150])
    with path.open("w", newline="") as f:
        csv.writer(f).writerows(rows)


def _write_config(path: Path, load_test_path: Path) -> None:
    config = {
        "project_name": "cli-test-project",
        "load_test": {"format": "locust_csv", "path": str(load_test_path)},
        "architecture": {
            "components": [
                {"name": "app_service", "kind": "application", "metrics": []},
            ]
        },
        "experiments_dir": str(path.parent / "experiments"),
    }
    path.write_text(yaml.safe_dump(config))


def test_help_lists_all_commands() -> None:
    result = runner.invoke(app, ["--help"])
    assert result.exit_code == 0
    assert "analyze" in result.output
    assert "demo" in result.output
    assert "compare" in result.output
    assert "experiment" in result.output


def test_version_flag() -> None:
    result = runner.invoke(app, ["--version"])
    assert result.exit_code == 0
    assert "perf-doctor" in result.output


def test_demo_runs_without_ai_and_saves_experiment(tmp_path: Path) -> None:
    experiments_dir = tmp_path / "experiments"
    result = runner.invoke(
        app, ["demo", "db_pool_exhaustion", "--experiments-dir", str(experiments_dir)]
    )
    assert result.exit_code == 0
    assert "db_pool" in result.output
    assert experiments_dir.exists()
    assert len(list(experiments_dir.iterdir())) == 1


def test_demo_rejects_unknown_scenario() -> None:
    result = runner.invoke(app, ["demo", "not_a_real_scenario"])
    assert result.exit_code == 1
    assert "Unknown scenario" in result.output


def test_demo_seed_override_is_deterministic(tmp_path: Path) -> None:
    dir_a = tmp_path / "a"
    dir_b = tmp_path / "b"
    result_a = runner.invoke(
        app, ["demo", "cpu_saturation", "--seed", "555", "--experiments-dir", str(dir_a)]
    )
    result_b = runner.invoke(
        app, ["demo", "cpu_saturation", "--seed", "555", "--experiments-dir", str(dir_b)]
    )
    assert result_a.exit_code == 0
    assert result_b.exit_code == 0
    # Same seed -> same evidence numbers embedded in the report text.
    assert result_a.output.split("Experiment:")[0] == result_b.output.split("Experiment:")[0]


def test_experiment_list_on_empty_directory(tmp_path: Path) -> None:
    empty_dir = str(tmp_path / "empty")
    result = runner.invoke(app, ["experiment", "list", "--experiments-dir", empty_dir])
    assert result.exit_code == 0
    assert "No experiments found" in result.output


def test_experiment_list_json_empty_directory(tmp_path: Path) -> None:
    empty_dir = tmp_path / "empty"
    result = runner.invoke(
        app, ["experiment", "list", "--experiments-dir", str(empty_dir), "--json"]
    )
    assert result.exit_code == 0
    assert json.loads(result.output) == []


def test_experiment_list_json_output(tmp_path: Path) -> None:
    load_test_path = tmp_path / "stats_history.csv"
    _write_locust_csv(load_test_path)
    config_path = tmp_path / "config.yaml"
    _write_config(config_path, load_test_path)
    experiments_dir = tmp_path / "experiments"

    runner.invoke(app, ["analyze", "--config", str(config_path), "--label", "run1"])
    runner.invoke(app, ["analyze", "--config", str(config_path), "--label", "run2"])

    result = runner.invoke(
        app, ["experiment", "list", "--experiments-dir", str(experiments_dir), "--json"]
    )
    assert result.exit_code == 0
    payload = json.loads(result.output)
    assert len(payload) == 2
    assert {entry["label"] for entry in payload} == {"run1", "run2"}
    assert all(entry["project_name"] == "cli-test-project" for entry in payload)


def test_analyze_end_to_end_with_locust_csv(tmp_path: Path) -> None:
    load_test_path = tmp_path / "stats_history.csv"
    _write_locust_csv(load_test_path)
    config_path = tmp_path / "config.yaml"
    _write_config(config_path, load_test_path)

    result = runner.invoke(app, ["analyze", "--config", str(config_path), "--label", "baseline"])
    assert result.exit_code == 0, result.output
    assert "Experiment saved" in result.output

    experiments_dir = tmp_path / "experiments"
    saved = list(experiments_dir.iterdir())
    assert len(saved) == 1
    assert (saved[0] / "report.md").exists()


def test_analyze_missing_config_exits_nonzero(tmp_path: Path) -> None:
    result = runner.invoke(app, ["analyze", "--config", str(tmp_path / "nope.yaml")])
    assert result.exit_code != 0


def test_experiment_show_and_compare_round_trip(tmp_path: Path) -> None:
    load_test_path = tmp_path / "stats_history.csv"
    _write_locust_csv(load_test_path)
    config_path = tmp_path / "config.yaml"
    _write_config(config_path, load_test_path)
    experiments_dir = tmp_path / "experiments"

    first = runner.invoke(app, ["analyze", "--config", str(config_path), "--label", "run1"])
    assert first.exit_code == 0
    second = runner.invoke(app, ["analyze", "--config", str(config_path), "--label", "run2"])
    assert second.exit_code == 0

    ids = sorted(p.name for p in experiments_dir.iterdir())
    assert len(ids) == 2

    show_result = runner.invoke(
        app, ["experiment", "show", ids[0], "--experiments-dir", str(experiments_dir)]
    )
    assert show_result.exit_code == 0
    assert "perf-doctor report" in show_result.output

    compare_result = runner.invoke(
        app, ["compare", ids[0], ids[1], "--experiments-dir", str(experiments_dir)]
    )
    assert compare_result.exit_code == 0
    assert "Outcome:" in compare_result.output


def test_analyze_json_output(tmp_path: Path) -> None:
    load_test_path = tmp_path / "stats_history.csv"
    _write_locust_csv(load_test_path)
    config_path = tmp_path / "config.yaml"
    _write_config(config_path, load_test_path)

    result = runner.invoke(app, ["analyze", "--config", str(config_path), "--json"])
    assert result.exit_code == 0
    payload = json.loads(result.output)
    assert "experiment_id" in payload
    assert "is_inconclusive" in payload


def test_compare_json_output(tmp_path: Path) -> None:
    load_test_path = tmp_path / "stats_history.csv"
    _write_locust_csv(load_test_path)
    config_path = tmp_path / "config.yaml"
    _write_config(config_path, load_test_path)
    experiments_dir = tmp_path / "experiments"

    runner.invoke(app, ["analyze", "--config", str(config_path), "--label", "run1"])
    runner.invoke(app, ["analyze", "--config", str(config_path), "--label", "run2"])
    ids = sorted(p.name for p in experiments_dir.iterdir())

    result = runner.invoke(
        app, ["compare", ids[0], ids[1], "--experiments-dir", str(experiments_dir), "--json"]
    )
    assert result.exit_code == 0
    payload = json.loads(result.output)
    assert payload["baseline_id"] == ids[0]
    assert payload["candidate_id"] == ids[1]
    assert "outcome" in payload


def test_experiment_show_missing_id_exits_nonzero(tmp_path: Path) -> None:
    result = runner.invoke(
        app, ["experiment", "show", "does-not-exist", "--experiments-dir", str(tmp_path)]
    )
    assert result.exit_code == 1


def test_experiment_show_output_creates_missing_parent_directories(tmp_path: Path) -> None:
    load_test_path = tmp_path / "stats_history.csv"
    _write_locust_csv(load_test_path)
    config_path = tmp_path / "config.yaml"
    _write_config(config_path, load_test_path)
    experiments_dir = tmp_path / "experiments"

    runner.invoke(app, ["analyze", "--config", str(config_path), "--label", "run1"])
    exp_id = next(experiments_dir.iterdir()).name

    output_path = tmp_path / "reports" / "nested" / "report.md"
    result = runner.invoke(
        app,
        [
            "experiment",
            "show",
            exp_id,
            "--experiments-dir",
            str(experiments_dir),
            "--output",
            str(output_path),
        ],
    )
    assert result.exit_code == 0
    assert output_path.exists()


def test_experiment_show_writes_report_to_output_file(tmp_path: Path) -> None:
    load_test_path = tmp_path / "stats_history.csv"
    _write_locust_csv(load_test_path)
    config_path = tmp_path / "config.yaml"
    _write_config(config_path, load_test_path)
    experiments_dir = tmp_path / "experiments"

    runner.invoke(app, ["analyze", "--config", str(config_path), "--label", "run1"])
    exp_id = next(experiments_dir.iterdir()).name

    output_path = tmp_path / "exported_report.md"
    result = runner.invoke(
        app,
        [
            "experiment",
            "show",
            exp_id,
            "--experiments-dir",
            str(experiments_dir),
            "--output",
            str(output_path),
        ],
    )
    assert result.exit_code == 0
    assert output_path.exists()
    assert "perf-doctor report" in output_path.read_text()
