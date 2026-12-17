"""CLI entrypoint.

Responsibility
--------------
Assemble the Typer application from its subcommands. This module contains
no analysis logic of its own -- see ``perf_doctor.cli.commands`` for each
command's implementation, which in turn delegates to the library modules.

Commands
--------
- ``analyze``: run the full pipeline (deterministic, plus optional AI)
  against a project config and persist the result as an experiment.
- ``init``: write a starter project config.
- ``demo``: run one of the five built-in synthetic scenarios through the
  same pipeline, no real load test or Prometheus required.
- ``experiment list`` / ``experiment show``: inspect stored experiments.
- ``compare``: compare a baseline experiment against a candidate.
"""

from __future__ import annotations

import sys

import typer

from perf_doctor import __version__
from perf_doctor.cli.commands import analyze, compare, demo, experiment
from perf_doctor.cli.commands import init as init_cmd

app = typer.Typer(
    name="perf-doctor",
    help="AI-assisted performance diagnostics for distributed systems.",
    no_args_is_help=True,
)

app.command("analyze")(analyze.analyze)
app.command("init")(init_cmd.init)
app.command("demo")(demo.demo)
app.command("compare")(compare.compare)
app.add_typer(experiment.app, name="experiment", help="Inspect stored experiments.")


def _version_callback(value: bool) -> None:
    if value:
        py_version = f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
        typer.echo(f"perf-doctor {__version__} (Python {py_version})")
        raise typer.Exit()


@app.callback()
def main(
    version: bool = typer.Option(
        False, "--version", callback=_version_callback, is_eager=True, help="Show version and exit."
    ),
) -> None:
    """perf-doctor: analyze load-test results, find scaling bottlenecks, get a
    concrete next experiment -- with or without AI."""


if __name__ == "__main__":
    app()
