"""Experiment filesystem store.

Responsibility
--------------
Persist and retrieve :class:`~perf_doctor.experiment.model.Experiment`
records on local disk, one directory per experiment, using plain JSON so
the artifacts are inspectable and diffable without any special tooling.

Layout
------
::

    <experiments_dir>/
      <experiment_id>/
        manifest.json     # metadata + config_snapshot + evidence + diagnosis + ai_hypothesis
        dataset.json       # normalized_dataset (kept separate: can be large)
        report.md           # rendered Markdown report (if generated)

Splitting the normalized dataset from the manifest, and the report from
both, mirrors the project's list of what an experiment contains
(configuration; normalized data; evidence; diagnosis; report) as distinct,
individually-inspectable files rather than one large opaque blob.

Input model
-----------
:class:`~perf_doctor.experiment.model.Experiment` (for ``save``), or an
experiment id / the base directory (for ``load`` / ``list``).

Output model
------------
``save`` returns the experiment's directory path. ``load`` returns a
reconstructed :class:`~perf_doctor.experiment.model.Experiment`. ``list``
returns lightweight :class:`~perf_doctor.experiment.model.ExperimentSummary`
records, cheap enough to load in bulk without parsing every dataset.json.

Limitations
-----------
No locking or concurrent-write protection -- this targets the common case
of a single engineer or a single CI job writing one experiment at a time.
Not a database: listing hundreds of thousands of experiments would require
reading that many manifest files, which is fine at the scale this tool
targets (dozens to low hundreds of load-test runs) but would not scale to
a shared multi-team experiment archive without further work.
"""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime
from pathlib import Path

from perf_doctor.experiment.model import Experiment, ExperimentMetadata, ExperimentSummary

_SLUG_PATTERN = re.compile(r"[^a-z0-9]+")


class ExperimentNotFoundError(Exception):
    pass


class ExperimentStore:
    def __init__(self, base_dir: str | Path) -> None:
        self.base_dir = Path(base_dir)
        self.base_dir.mkdir(parents=True, exist_ok=True)

    def save(self, experiment: Experiment) -> Path:
        exp_dir = self.base_dir / experiment.metadata.id
        exp_dir.mkdir(parents=True, exist_ok=True)

        manifest = {
            "metadata": experiment.metadata.model_dump(mode="json"),
            "config_snapshot": experiment.config_snapshot,
            "evidence": experiment.evidence.model_dump(mode="json"),
            "diagnosis": experiment.diagnosis.model_dump(mode="json"),
            "ai_hypothesis": (
                experiment.ai_hypothesis.model_dump(mode="json")
                if experiment.ai_hypothesis
                else None
            ),
        }
        (exp_dir / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        (exp_dir / "dataset.json").write_text(
            json.dumps(experiment.normalized_dataset, indent=2), encoding="utf-8"
        )
        if experiment.report_markdown is not None:
            (exp_dir / "report.md").write_text(experiment.report_markdown, encoding="utf-8")

        return exp_dir

    def load(self, experiment_id: str) -> Experiment:
        exp_dir = self.base_dir / experiment_id
        manifest_path = exp_dir / "manifest.json"
        dataset_path = exp_dir / "dataset.json"
        if not manifest_path.exists():
            raise ExperimentNotFoundError(
                f"No experiment found with id {experiment_id!r} in {self.base_dir}"
            )

        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        dataset = (
            json.loads(dataset_path.read_text(encoding="utf-8")) if dataset_path.exists() else {}
        )
        report_path = exp_dir / "report.md"
        report_markdown = report_path.read_text(encoding="utf-8") if report_path.exists() else None

        return Experiment(
            metadata=ExperimentMetadata.model_validate(manifest["metadata"]),
            config_snapshot=manifest["config_snapshot"],
            normalized_dataset=dataset,
            evidence=manifest["evidence"],
            diagnosis=manifest["diagnosis"],
            ai_hypothesis=manifest.get("ai_hypothesis"),
            report_markdown=report_markdown,
        )

    def list(self) -> list[ExperimentSummary]:
        summaries: list[ExperimentSummary] = []
        if not self.base_dir.exists():
            return summaries
        for child in sorted(self.base_dir.iterdir()):
            manifest_path = child / "manifest.json"
            if not manifest_path.exists():
                continue
            try:
                experiment = self.load(child.name)
            except (json.JSONDecodeError, KeyError, OSError) as exc:
                # A partially-written or corrupted experiment directory
                # shouldn't break `experiment list` for everything else.
                import sys

                print(
                    f"warning: skipping unreadable experiment {child.name!r}: {exc}",
                    file=sys.stderr,
                )
                continue
            summaries.append(ExperimentSummary.from_experiment(experiment))
        return sorted(summaries, key=lambda s: s.created_at, reverse=True)


def generate_experiment_id(
    project_name: str, label: str | None, created_at: datetime | None = None
) -> str:
    created_at = created_at or datetime.now(tz=UTC)
    timestamp = created_at.strftime("%Y%m%dT%H%M%S")
    slug_source = label or project_name
    slug = _SLUG_PATTERN.sub("-", slug_source.lower()).strip("-") or "experiment"
    return f"{timestamp}-{slug}"
