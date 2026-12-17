"""`perf-doctor init` command.

Responsibility
--------------
Write a small, valid starter project config so a new user has something to
edit before running ``analyze``. The template validates against
``AppConfig`` through the normal config loader; only the paths, Prometheus
URL and component names are meant to be edited.
"""

from __future__ import annotations

from pathlib import Path

import typer
from rich.console import Console

console = Console()

STARTER_CONFIG = """\
project_name: my-service

load_test:
  format: locust_csv          # or k6_json
  path: ./results/locust_stats_history.csv

prometheus:
  base_url: http://localhost:9090
  queries:
    cpu_utilization: 'avg(rate(process_cpu_seconds_total[1m]))'

architecture:
  components:
    - name: my_service
      kind: application
      metrics: [cpu_utilization]
"""


def init(
    path: Path = typer.Argument(
        Path("perf-doctor.yaml"), help="Where to write the starter config."
    ),
    force: bool = typer.Option(
        False, "--force", help="Overwrite the file if it already exists."
    ),
) -> None:
    """Write a starter project config you can edit, then pass to `analyze`."""
    if path.exists() and not force:
        console.print(f"[red]{path} already exists.[/red] Use --force to overwrite it.")
        raise typer.Exit(code=1)

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(STARTER_CONFIG, encoding="utf-8")
    console.print(f"Wrote starter config to [bold]{path}[/bold].")
    console.print("Edit the load-test path, Prometheus URL and components, then run:")
    console.print(f"  perf-doctor analyze --config {path} --no-ai")
