"""Deterministic pipeline orchestration.

Responsibility
--------------
Wire together normalization -> analysis -> evidence -> diagnosis into a
single call, exactly matching the deterministic half of the pipeline
described in the project README. This is the shared entrypoint used by
both the CLI's ``analyze`` command and the test suite, so there is exactly
one place that defines "what does a full deterministic run consist of".

Input model
-----------
A :class:`~perf_doctor.timeseries.model.WorkloadDataset`, an optional
:class:`~perf_doctor.timeseries.model.MetricsDataset`, and an
:class:`~perf_doctor.config.models.AppConfig`.

Output model
------------
:class:`DeterministicRunResult`, bundling every intermediate artifact
(normalized dataset, analysis result, evidence bundle, diagnosis result) --
each of which is also what gets persisted into an experiment record (see
``perf_doctor.experiment``).

Limitations
-----------
This module deliberately does not know about AI or about the CLI; adding
the optional AI pass happens one layer up, in the CLI's ``analyze``
command, precisely so that the deterministic pipeline can be exercised (and
tested) with zero AI-related imports or side effects.
"""

from __future__ import annotations

from dataclasses import dataclass

from perf_doctor.analysis.engine import AnalysisResult, run_analysis
from perf_doctor.config.models import AppConfig
from perf_doctor.diagnosis.hypothesis import DiagnosisResult
from perf_doctor.diagnosis.rules import diagnose
from perf_doctor.evidence.builder import build_evidence
from perf_doctor.evidence.model import EvidenceBundle
from perf_doctor.timeseries.model import MetricsDataset, WorkloadDataset
from perf_doctor.timeseries.normalization import normalize
from perf_doctor.timeseries.normalized import NormalizedDataset


@dataclass
class DeterministicRunResult:
    normalized: NormalizedDataset
    analysis: AnalysisResult
    evidence: EvidenceBundle
    diagnosis: DiagnosisResult


def run_deterministic_pipeline(
    workload: WorkloadDataset,
    metrics: MetricsDataset | None,
    config: AppConfig,
) -> DeterministicRunResult:
    normalized = normalize(
        workload,
        metrics,
        frequency_seconds=config.resampling.frequency_seconds,
        interpolation_limit=config.resampling.interpolation_limit,
    )
    analysis = run_analysis(normalized, config)
    evidence = build_evidence(analysis, config.architecture, normalized.start, normalized.end)
    diagnosis = diagnose(evidence, config.architecture, config.analysis)
    return DeterministicRunResult(
        normalized=normalized, analysis=analysis, evidence=evidence, diagnosis=diagnosis
    )
