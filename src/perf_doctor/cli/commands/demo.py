"""`perf-doctor demo` command.

Responsibility
--------------
Run one of the five built-in synthetic scenarios (see
``perf_doctor.synthetic``) through the exact same deterministic pipeline
``analyze`` uses, with no config file, no real load test, and no
Prometheus server required. This exists so a new user can see what
perf-doctor actually does within seconds of installing it, and so the
scenarios that back the test suite are also a first-class, browsable part
of the product.

Limitations
-----------
Always runs deterministic-only (no AI) -- the synthetic scenarios exist to
demonstrate and regression-test the rule engine, not the AI layer.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import typer
from rich.console import Console

from perf_doctor.config.models import AppConfig, LoadTestSourceConfig
from perf_doctor.experiment.model import Experiment, ExperimentMetadata
from perf_doctor.experiment.store import ExperimentStore, generate_experiment_id
from perf_doctor.pipeline import run_deterministic_pipeline
from perf_doctor.report.markdown import render_report
from perf_doctor.synthetic.generators import SCENARIOS

console = Console()


def demo(
    scenario: str = typer.Argument(
        ..., help=f"Synthetic scenario to run. One of: {', '.join(SCENARIOS)}"
    ),
    experiments_dir: Path = typer.Option(Path("./experiments"), "--experiments-dir"),
    save: bool = typer.Option(True, help="Save the result as an experiment."),
    seed: int | None = typer.Option(
        None,
        "--seed",
        help="Override the scenario's default random seed (for exploring variation).",
    ),
) -> None:
    """Run a built-in synthetic bottleneck scenario end to end, no setup required."""
    if scenario not in SCENARIOS:
        console.print(f"[red]Unknown scenario {scenario!r}.[/red]")
        console.print(f"Available scenarios: {', '.join(SCENARIOS)}")
        raise typer.Exit(code=1)

    generated = SCENARIOS[scenario](seed=seed) if seed is not None else SCENARIOS[scenario]()
    config = AppConfig(
        project_name=f"demo-{scenario}",
        load_test=LoadTestSourceConfig(format="locust_csv", path=Path("synthetic://in-memory")),
        architecture=generated.architecture,
    )
    result = run_deterministic_pipeline(generated.workload, generated.metrics, config)

    exp_id = generate_experiment_id(config.project_name, "demo")
    report_md = render_report(
        project_name=config.project_name,
        experiment_id=exp_id,
        evidence=result.evidence,
        rule_engine_hypothesis=result.diagnosis.primary,
        ai_hypothesis=None,
    )
    console.print(report_md)

    if save:
        experiment = Experiment(
            metadata=ExperimentMetadata(
                id=exp_id,
                project_name=config.project_name,
                created_at=datetime.now(tz=UTC),
                label="demo",
                load_test_format="locust_csv",
            ),
            config_snapshot=config.model_dump(mode="json"),
            normalized_dataset=result.normalized.to_serializable(),
            evidence=result.evidence,
            diagnosis=result.diagnosis,
            report_markdown=report_md,
        )
        store = ExperimentStore(experiments_dir)
        saved_path = store.save(experiment)
        console.print(f"\n[dim]Saved to {saved_path}[/dim]")
