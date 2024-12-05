"""Experiment data model.

Responsibility
--------------
Define what perf-doctor persists for a single analysis run: enough to
fully reproduce the reasoning behind a diagnosis later, without re-running
anything, and enough to compare two runs against each other (see
``perf_doctor.experiment.compare``).

Input model
-----------
Produced by the CLI's ``analyze`` command after running the deterministic
pipeline (and, optionally, the AI layer).

Output model
------------
:class:`Experiment`, containing:

- ``metadata``: id, project name, timestamp, optional user label.
- ``config_snapshot``: the exact :class:`~perf_doctor.config.models.AppConfig`
  used, serialized -- so a stored experiment records not just its result
  but the thresholds and architecture context that produced it.
- ``normalized_dataset``: the full aligned workload+metrics time series
  (see :meth:`~perf_doctor.timeseries.normalized.NormalizedDataset.to_serializable`).
- ``evidence``: the :class:`~perf_doctor.evidence.model.EvidenceBundle`.
- ``diagnosis``: the deterministic
  :class:`~perf_doctor.diagnosis.hypothesis.DiagnosisResult`.
- ``ai_hypothesis``: the AI layer's :class:`~perf_doctor.diagnosis.hypothesis.Hypothesis`,
  if AI was enabled for this run, else ``None``.
- ``report_markdown``: the rendered Markdown report, stored alongside the
  structured data for convenience.

Limitations
-----------
This model does not store the *raw*, pre-normalization load-test or
Prometheus data -- only the normalized, aligned result. Re-running
normalization with different settings against the same raw inputs requires
re-running the analysis from the original source files.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from perf_doctor.diagnosis.hypothesis import DiagnosisResult, Hypothesis
from perf_doctor.evidence.model import EvidenceBundle


class ExperimentMetadata(BaseModel):
    id: str
    project_name: str
    created_at: datetime
    label: str | None = None
    load_test_format: str
    ai_enabled: bool = False


class Experiment(BaseModel):
    metadata: ExperimentMetadata
    config_snapshot: dict[str, Any]
    normalized_dataset: dict[str, Any]
    evidence: EvidenceBundle
    diagnosis: DiagnosisResult
    ai_hypothesis: Hypothesis | None = None
    report_markdown: str | None = None

    @property
    def final_hypothesis(self) -> Hypothesis | None:
        """The AI hypothesis if one was generated, otherwise the
        deterministic rule engine's primary hypothesis. This is the single
        hypothesis a report should present as *the* answer, while still
        preserving the rule engine's own result in ``diagnosis`` for
        traceability."""
        return self.ai_hypothesis or self.diagnosis.primary


class ExperimentSummary(BaseModel):
    """A lightweight index entry, cheap to load in bulk for `experiment list`."""

    id: str
    project_name: str
    created_at: datetime
    label: str | None = None
    primary_component: str | None = None
    confidence: str | None = None
    is_inconclusive: bool = Field(default=True)

    @classmethod
    def from_experiment(cls, experiment: Experiment) -> ExperimentSummary:
        primary = experiment.final_hypothesis
        return cls(
            id=experiment.metadata.id,
            project_name=experiment.metadata.project_name,
            created_at=experiment.metadata.created_at,
            label=experiment.metadata.label,
            primary_component=primary.component if primary else None,
            confidence=primary.confidence if primary else None,
            is_inconclusive=experiment.diagnosis.is_inconclusive,
        )
