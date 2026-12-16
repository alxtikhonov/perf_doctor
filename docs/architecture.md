# Architecture

perf-doctor is a pipeline of small, single-responsibility modules. Every
stage takes a typed input and produces a typed output; nothing passes raw
dictionaries or DataFrames across a module boundary that isn't explicitly
documented to accept one. This document walks the pipeline stage by stage,
matching the package layout under `src/perf_doctor/`.

![perf-doctor architecture](../assets/architecture.svg)

```
Load Test Results ──┐
                     ├──▶ Time Normalization ──▶ Deterministic Performance Analysis
Prometheus Metrics ──┘                                        │
                                                                ▼
                                                        Evidence Builder
                                                                │
                                                                ▼
                                                     Rule-Based Diagnosis  ◀── always runs
                                                                │
                                                    (optional)  ▼
                                                        AI Analysis
                                                                │
                                                                ▼
                                                     Engineering Hypothesis
                                                                │
                                                                ▼
                                                Recommended Validation Experiment
```

## 1. Ingestion (`perf_doctor.ingestion`)

The only layer allowed to know about source-specific formats.

- `ingestion.loadtest.locust_csv` / `ingestion.loadtest.k6_json` parse
  load-test output into a `WorkloadDataset` (throughput, latency
  percentiles, error rate, concurrency).
- `ingestion.metrics.prometheus` queries Prometheus's `query_range` API and
  returns a `MetricsDataset` keyed by the *logical* metric names your
  config declares (not raw PromQL).

Both produce the same internal type: `perf_doctor.timeseries.model.TimeSeries`.

## 2. Time-series model (`perf_doctor.timeseries`)

`model.py` defines `TimeSeries`, `WorkloadDataset`, `MetricsDataset` --
source-agnostic, unit-tagged, pandas-convertible. `resampling.py` and
`normalization.py` align workload and metrics onto one regular time grid
(`NormalizedDataset`), intersecting their time windows rather than
extrapolating into regions only one side covers.

## 3. Deterministic analysis (`perf_doctor.analysis`)

Five independent detectors, each a pure function of a `pandas.Series` (or
two, for correlation) plus a thresholds config:

- `plateau.py` — throughput plateau detection (quantile-binned slope-ratio).
- `inflection.py` — latency inflection detection (same binning, opposite
  direction, with a sustained-window + minimum-magnitude guard against
  noise).
- `saturation.py` — sustained resource saturation vs. a declared capacity
  or an assumed 0–1 ratio.
- `trend.py` — statistically significant monotonic trends (linear
  regression + a minimum relative-slope filter).
- `correlation.py` — Pearson + Spearman between each metric and the
  primary latency percentile.

`engine.py` (`run_analysis`) runs all five against a `NormalizedDataset`
and returns a flat `AnalysisResult`. See each module's docstring for its
algorithm and stated limitations -- they're deliberately explicit about
what each detector does *not* claim to do.

## 4. Evidence (`perf_doctor.evidence`)

`builder.py` turns an `AnalysisResult` into an `EvidenceBundle`: every
detected signal becomes a categorized `EvidenceItem` (see
[`docs/evidence-model.md`](evidence-model.md)), resolved to an architecture
component where the config makes that possible. This bundle -- not the
normalized dataset, not raw signals -- is the boundary the AI layer is
allowed to see past.

## 5. Rule-based diagnosis (`perf_doctor.diagnosis`)

`rules.py` scores every declared architecture component as a bottleneck
candidate using only the evidence bundle, requiring multiple independent
signal categories before promoting a candidate to a primary hypothesis.
`archetypes.py` supplies the human-readable framing (hypothesis wording,
recommended experiment, variables to hold constant) for the built-in
component kinds: connection pool, application/CPU, queue consumer,
downstream dependency -- plus a generic fallback for anything else. See
[`docs/rules.md`](rules.md) for the scoring algorithm.

This stage always runs, and `perf-doctor analyze --no-ai` stops here.

## 6. Optional AI (`perf_doctor.ai`)

An `AIProvider` abstraction with a `NullAIProvider` (default, no-op
pass-through) and an `OpenAICompatibleProvider`. See
[`docs/ai-provider.md`](ai-provider.md) for the full contract, including
how structured output is validated and grounded against the evidence
bundle before being accepted.

## 7. Experiments (`perf_doctor.experiment`)

`model.py` / `store.py` persist a full run (config snapshot, normalized
dataset, evidence, diagnosis, optional AI hypothesis, rendered report) as a
directory on disk. `compare.py` compares two stored experiments and
classifies the outcome (`validated` / `refuted` / `unresolved` / ...),
which is the only mechanism that ever moves a hypothesis's `status` past
`"hypothesis"`.

## 8. Reports (`perf_doctor.report`)

`markdown.py` renders the final Markdown report from an experiment's
evidence + hypothesis. Pure presentation -- no analysis happens here.

## 9. CLI (`perf_doctor.cli`)

Thin Typer wiring over the above; see `perf_doctor/cli/commands/`. No
command contains analysis logic -- each is a straight-line call into the
library.

## Extensibility

- **New load-test format**: implement `ingestion.loadtest.base.LoadTestParser`,
  register it in `ingestion.loadtest.get_parser`.
- **New metrics backend**: implement `ingestion.metrics.base.MetricsCollector`.
- **New AI provider**: implement `ai.provider.AIProvider`, add a branch in
  `ai.factory.build_ai_provider`. No other module needs to change.
- **New component archetype**: add a `ComponentArchetype` in
  `diagnosis.archetypes` and a keyword match in `archetype_for_kind`.
