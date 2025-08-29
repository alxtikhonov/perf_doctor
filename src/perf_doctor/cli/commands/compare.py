"""`perf-doctor compare` command.

Responsibility
--------------
Compare two stored experiments -- typically a "baseline" and a run taken
after applying the baseline's recommended experiment -- and report whether
the outcome validates, refutes, or leaves unresolved the baseline's primary
hypothesis. Thin wrapper around
``perf_doctor.experiment.compare.compare_experiments``.
"""

from __future__ import annotations

from pathlib import Path

import typer
from rich.console import Console

from perf_doctor.experiment.compare import compare_experiments
from perf_doctor.experiment.store import ExperimentNotFoundError, ExperimentStore

console = Console()

_OUTCOME_STYLES = {
    "validated": "bold green",
    "refuted": "bold red",
    "different_bottleneck_emerged": "bold yellow",
    "unresolved": "yellow",
    "baseline_inconclusive": "dim",
    "inconclusive": "dim",
}


def compare(
    baseline_id: str = typer.Argument(..., help="Experiment id to use as the baseline."),
    candidate_id: str = typer.Argument(..., help="Experiment id to compare against the baseline."),
    experiments_dir: Path = typer.Option(Path("./experiments"), "--experiments-dir"),
    json_output: bool = typer.Option(False, "--json", help="Print the comparison result as JSON."),
) -> None:
    """Compare a baseline experiment against a later (e.g. optimized) run."""
    store = ExperimentStore(experiments_dir)
    try:
        baseline = store.load(baseline_id)
        candidate = store.load(candidate_id)
    except ExperimentNotFoundError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=1) from exc

    result = compare_experiments(baseline, candidate)

    if json_output:
        console.print_json(result.model_dump_json())
        return

    style = _OUTCOME_STYLES.get(result.outcome, "")
    console.print(f"[{style}]Outcome: {result.outcome}[/{style}]")
    console.print(result.summary)
    console.print()
    if result.throughput_delta_pct is not None:
        console.print(f"Throughput change: {result.throughput_delta_pct:+.1f}%")
    if result.latency_delta_pct is not None:
        console.print(f"Latency change:    {result.latency_delta_pct:+.1f}%")
    if result.error_rate_delta_pct is not None:
        console.print(f"Error rate change: {result.error_rate_delta_pct:+.1f}%")

    if result.updated_baseline_hypothesis is not None:
        console.print()
        console.print(
            f"[bold]Baseline hypothesis status updated to:[/bold] "
            f"{result.updated_baseline_hypothesis.status}"
        )
