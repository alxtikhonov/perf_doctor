"""`perf-doctor experiment` command group.

Responsibility
--------------
Let a user browse and inspect experiments already saved by ``analyze`` or
``demo``, without re-running any analysis.

Subcommands
-----------
- ``list``: a table of every stored experiment (id, project, label,
  primary component, confidence, timestamp).
- ``show``: print a stored experiment's Markdown report, or its raw JSON
  with ``--json`` for scripting/piping into other tools.
"""

from __future__ import annotations

from pathlib import Path

import typer
from rich.console import Console
from rich.table import Table

from perf_doctor.experiment.store import ExperimentNotFoundError, ExperimentStore

app = typer.Typer(no_args_is_help=True)
console = Console()


@app.command("list")
def list_experiments(
    experiments_dir: Path = typer.Option(Path("./experiments"), "--experiments-dir"),
) -> None:
    """List every experiment stored under the given directory."""
    store = ExperimentStore(experiments_dir)
    summaries = store.list()
    if not summaries:
        console.print(f"No experiments found under {experiments_dir}.")
        return

    table = Table("ID", "Project", "Label", "Component", "Confidence", "Created")
    for summary in summaries:
        table.add_row(
            summary.id,
            summary.project_name,
            summary.label or "-",
            summary.primary_component or "(inconclusive)",
            summary.confidence or "-",
            summary.created_at.isoformat(timespec="seconds"),
        )
    console.print(table)


@app.command("show")
def show_experiment(
    experiment_id: str = typer.Argument(..., help="Experiment id, as shown by `experiment list`."),
    experiments_dir: Path = typer.Option(Path("./experiments"), "--experiments-dir"),
    json_output: bool = typer.Option(False, "--json", help="Print the raw experiment as JSON."),
) -> None:
    """Show a stored experiment's report (or raw JSON with --json)."""
    store = ExperimentStore(experiments_dir)
    try:
        experiment = store.load(experiment_id)
    except ExperimentNotFoundError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=1) from exc

    if json_output:
        console.print_json(experiment.model_dump_json())
    elif experiment.report_markdown:
        console.print(experiment.report_markdown)
    else:
        console.print("[dim](no report stored for this experiment)[/dim]")
