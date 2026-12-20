"""`perf-doctor analyze` command.

Responsibility
--------------
Wire together every stage of the pipeline for a real project: load config
-> parse load-test results -> collect Prometheus metrics (if configured)
-> run the deterministic pipeline -> optionally run AI -> render a report
-> persist an experiment. This is the command the whole tool exists to
support, and it works completely without AI: ``perf-doctor analyze
--no-ai`` never imports anything from ``perf_doctor.ai``.

Failure handling
-----------------
Each external boundary (config, load-test parsing, Prometheus, AI) fails
loudly and specifically rather than falling through to a generic error --
except Prometheus and AI, which are treated as genuinely optional: if
Prometheus is unreachable, the run continues with load-test data alone
(with a clear warning), and if the AI provider fails, the run falls back to
the deterministic result rather than aborting a perfectly good analysis.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import typer
from rich.console import Console

from perf_doctor.ai.errors import AIProviderError
from perf_doctor.ai.factory import build_ai_provider
from perf_doctor.ai.schema import AIAnalysisRequest
from perf_doctor.config.loader import ConfigError, load_config
from perf_doctor.config.models import AppConfig
from perf_doctor.diagnosis.hypothesis import Hypothesis
from perf_doctor.experiment.model import Experiment, ExperimentMetadata
from perf_doctor.experiment.store import ExperimentStore, generate_experiment_id
from perf_doctor.ingestion.loadtest import get_parser
from perf_doctor.ingestion.loadtest.base import LoadTestParseError, UnsupportedLoadTestFormatError
from perf_doctor.ingestion.metrics.base import MetricsCollectorError
from perf_doctor.ingestion.metrics.prometheus import PrometheusCollector
from perf_doctor.pipeline import DeterministicRunResult, run_deterministic_pipeline
from perf_doctor.report.markdown import render_report
from perf_doctor.timeseries.model import MetricsDataset, WorkloadDataset
from perf_doctor.timeseries.normalization import NormalizationError

console = Console()


def analyze(
    config_path: Path = typer.Option(
        ..., "--config", "-c", exists=True, help="Path to the perf-doctor project config YAML."
    ),
    label: str | None = typer.Option(
        None, "--label", help="Optional label for this experiment, e.g. 'baseline'."
    ),
    no_ai: bool = typer.Option(
        False, "--no-ai", help="Disable AI analysis for this run, regardless of config."
    ),
    experiments_dir: Path | None = typer.Option(
        None, "--experiments-dir", help="Override the experiments directory from config."
    ),
    json_output: bool = typer.Option(
        False, "--json", help="Print a JSON summary instead of formatted console output."
    ),
) -> None:
    """Analyze a load test + metrics and produce an engineering hypothesis."""
    config = _load_config_or_exit(config_path)
    _warn_on_unqueried_metrics(config)
    workload = _parse_load_test_or_exit(config)
    metrics = _collect_metrics_or_warn(config, workload)

    try:
        result = run_deterministic_pipeline(workload, metrics, config)
    except NormalizationError as exc:
        console.print(f"[red]Normalization error:[/red] {exc}")
        raise typer.Exit(code=1) from exc

    ai_hypothesis = None
    if config.ai.enabled and not no_ai:
        ai_hypothesis = _run_ai_or_warn(config, result)

    exp_id = generate_experiment_id(config.project_name, label)
    report_md = render_report(
        project_name=config.project_name,
        experiment_id=exp_id,
        evidence=result.evidence,
        rule_engine_hypothesis=result.diagnosis.primary,
        ai_hypothesis=ai_hypothesis,
    )

    experiment = Experiment(
        metadata=ExperimentMetadata(
            id=exp_id,
            project_name=config.project_name,
            created_at=datetime.now(tz=UTC),
            label=label,
            load_test_format=config.load_test.format,
            ai_enabled=ai_hypothesis is not None,
        ),
        config_snapshot=config.model_dump(mode="json"),
        normalized_dataset=result.normalized.to_serializable(),
        evidence=result.evidence,
        diagnosis=result.diagnosis,
        ai_hypothesis=ai_hypothesis,
        report_markdown=report_md,
    )

    store = ExperimentStore(experiments_dir or config.experiments_dir)
    saved_path = store.save(experiment)

    final = experiment.final_hypothesis

    if json_output:
        console.print_json(
            data={
                "experiment_id": exp_id,
                "saved_path": str(saved_path),
                "is_inconclusive": result.diagnosis.is_inconclusive,
                "component": final.component if final else None,
                "confidence": final.confidence if final else None,
                "primary_hypothesis": final.primary_hypothesis if final else None,
            }
        )
        return

    console.print(f"[bold green]Experiment saved:[/bold green] {saved_path}")
    if final is not None and final.component is not None:
        console.print(
            f"[bold]Primary hypothesis ({final.component}):[/bold] {final.primary_hypothesis}"
        )
        console.print(f"Confidence: {final.confidence}")
    else:
        console.print(
            "[bold]No component crossed the evidence threshold.[/bold] See the report for details."
        )
    console.print(f"Report: {saved_path / 'report.md'}")


def _load_config_or_exit(config_path: Path) -> AppConfig:
    try:
        return load_config(config_path)
    except ConfigError as exc:
        console.print(f"[red]Config error:[/red] {exc}")
        raise typer.Exit(code=1) from exc


def _warn_on_unqueried_metrics(config: AppConfig) -> None:
    missing = config.unqueried_architecture_metrics()
    if missing:
        console.print(
            f"[yellow]Warning:[/yellow] {len(missing)} metric(s) declared in "
            f"architecture components have no matching Prometheus query and will "
            f"never produce evidence: {', '.join(missing)}"
        )


def _parse_load_test_or_exit(config: AppConfig) -> WorkloadDataset:
    try:
        parser = get_parser(config.load_test.format, bucket_seconds=config.load_test.bucket_seconds)
        return parser.parse(config.load_test.path)
    except (UnsupportedLoadTestFormatError, LoadTestParseError) as exc:
        console.print(f"[red]Failed to parse load-test results:[/red] {exc}")
        raise typer.Exit(code=1) from exc


def _collect_metrics_or_warn(config: AppConfig, workload: WorkloadDataset) -> MetricsDataset | None:
    if config.prometheus is None:
        return None
    start, end = workload.throughput_rps.start, workload.throughput_rps.end
    if start is None or end is None:
        console.print(
            "[yellow]Warning:[/yellow] load-test data has no time range; skipping Prometheus."
        )
        return None
    try:
        collector = PrometheusCollector(
            base_url=config.prometheus.base_url,
            step_seconds=config.prometheus.step_seconds,
            timeout_seconds=config.prometheus.timeout_seconds,
        )
        return collector.collect(config.prometheus.queries, start, end)
    except MetricsCollectorError as exc:
        console.print(f"[yellow]Warning:[/yellow] could not collect Prometheus metrics: {exc}")
        console.print("[yellow]Continuing with load-test data only.[/yellow]")
        return None


def _run_ai_or_warn(config: AppConfig, result: DeterministicRunResult) -> Hypothesis | None:
    provider = build_ai_provider(config.ai)
    try:
        request = AIAnalysisRequest(
            evidence=result.evidence,
            deterministic_diagnosis=result.diagnosis,
            architecture=config.architecture,
            max_output_tokens=config.ai.max_output_tokens,
        )
        return provider.generate_hypothesis(request)
    except AIProviderError as exc:
        console.print(
            f"[yellow]Warning:[/yellow] AI analysis failed, falling back to the "
            f"deterministic result: {exc}"
        )
        return None
