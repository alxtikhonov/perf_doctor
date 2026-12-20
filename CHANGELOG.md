# Changelog

All notable changes to this project are documented here. Format loosely
follows [Keep a Changelog](https://keepachangelog.com/en/1.0.0/).

## [Unreleased]

### Added
- `load_test.bucket_seconds` exposes the k6 parser's aggregation bucket width
  in YAML (`perf-doctor analyze` passes it to the parser). Defaults to 1 s and
  must be positive; Locust CSV is already aggregated and ignores it.

## [1.1.2] - 2026-06-11

### Fixed
- `ResamplingConfig` and `PrometheusSourceConfig` accepted non-positive
  `frequency_seconds`/`step_seconds`/`timeout_seconds`, which could crash
  `pandas.resample` deep in the pipeline instead of failing config
  validation with a clear message.

## [1.1.1] - 2026-05-28

### Fixed
- `experiment show --output` failed if the target directory didn't
  already exist.
- Component archetype keyword matching had substring collisions:
  a component with `kind: worker_pool` incorrectly matched the DB
  connection-pool archetype (via the substring `"pool"`), and
  `kind: external_service` incorrectly matched the CPU-saturation
  archetype (via the substring `"service"`). Overly generic
  single-word keywords were removed; ambiguous `kind` values now fall
  back to the generic archetype instead of silently mismatching.

## [1.1.0] - 2026-04-23

### Added
- `experiment show --output <path>` to export a stored report to a file.

### Changed
- Capped numpy/scipy major version bounds after validating against
  their latest releases.

## [1.0.1] - 2026-04-14

### Fixed
- `K6JsonParser(bucket_seconds=0)` crashed deep inside `pandas.resample`
  with a cryptic `ZeroDivisionError` instead of failing fast with a
  clear error.
- `experiment list` silently swallowed corrupted experiment directories
  with no indication anything was skipped; now prints a warning to
  stderr and continues.

## [1.0.0] - 2026-04-02

The first stable release. Every module described in the original project
brief is implemented and tested: load-test parsers (Locust CSV, k6 JSON),
a Prometheus collector, time normalization, the five deterministic
detectors, evidence building, rule-based diagnosis with four component
archetypes plus an honest inconclusive fallback, an optional grounded AI
layer, experiment persistence and comparison, Markdown reports, and a
complete CLI -- all covered by unit and end-to-end synthetic-scenario
tests, all passing `ruff`, `ruff format --check`, and `mypy --strict`.

### Changed
- Development status classifier: Alpha -> Production/Stable.
- No breaking API or config changes since 0.9.0; this release is a
  stability and documentation milestone, not a feature milestone.

### Added
- Nothing new since 0.9.0 beyond this changelog entry -- see the full
  history above for everything that led here.

## [0.9.0] - 2025-11-11

### Added
- `AppConfig.unqueried_architecture_metrics()`; `analyze` now warns when
  a declared component metric has no matching Prometheus query.
- `docs/ROADMAP.md`.
- PEP 561 `py.typed` marker.

### Fixed
- Config-not-found error didn't show the working directory it was
  resolved against.

## [0.8.0] - 2025-08-29

### Added
- `--json` output flag on `analyze` and `compare` for CI/scripting use.
- Pre-commit configuration and a Makefile for common dev commands.

### Fixed
- Prometheus collector silently summed `NaN`/`+Inf`/`-Inf` string samples
  into merged multi-series points instead of dropping them.

## [0.7.0] - 2025-07-16

### Added
- Full documentation set: `docs/architecture.md`, `docs/evidence-model.md`,
  `docs/rules.md`, `docs/ai-provider.md`.
- CONTRIBUTING.md, CODE_OF_CONDUCT.md, SECURITY.md.
- GitHub Actions CI (ruff, mypy, pytest on 3.12/3.13).
- Issue and PR templates.

## [0.6.0] - 2025-02-03

### Added
- `perf-doctor` CLI: `analyze`, `demo`, `compare`, `experiment list/show`.
- `perf-doctor analyze --no-ai` as a first-class, fully supported mode.

## [0.5.0] - 2024-12-10

### Added
- Experiment persistence (`ExperimentStore`): config snapshot, normalized
  dataset, evidence, diagnosis, optional AI hypothesis and rendered report
  stored per run.
- Baseline-vs-optimized experiment comparison with
  validated/refuted/unresolved classification.
- Markdown report renderer.

## [0.4.0] - 2024-10-10

### Added
- `AIProvider` abstraction, `NullAIProvider` (default no-AI mode),
  `OpenAICompatibleProvider`.
- Strict structured AI output schema mirroring the deterministic
  `Hypothesis` model.
- Grounding validation rejecting AI claims not backed by the evidence
  bundle (fabricated components, invented evidence categories).
- Bounded prompt builder -- AI never receives raw time series.

### Fixed
- `DiagnosisResult.is_inconclusive` never returned `True`, because the
  rule engine always returns a fallback hypothesis rather than an empty
  list.

## [0.3.0] - 2024-09-06

### Added
- Five deterministic synthetic bottleneck scenarios (DB pool exhaustion,
  CPU saturation, Kafka consumer saturation, slow downstream dependency,
  inconclusive) and end-to-end tests proving the rule engine identifies
  each one without AI.
- Deterministic pipeline orchestration (`perf_doctor.pipeline`).

### Fixed
- Saturation curves in two synthetic scenarios weren't sustained long
  enough to cross the default detection threshold.

## [0.2.0] - 2024-07-16

### Added
- Evidence model and builder.
- Rule-based diagnosis engine, requiring multiple independent evidence
  categories before attributing a bottleneck to a component. Component
  archetypes for connection pools, CPU/application, queue consumers, and
  downstream dependencies.

## [0.1.0] - 2024-04-10

### Added
- Core internal time-series model; Locust CSV and k6 JSON parsers;
  Prometheus collector; time normalization and resampling.
- Deterministic analysis detectors: throughput plateau, latency
  inflection, resource saturation, trend detection, Pearson/Spearman
  correlation.

[Unreleased]: https://github.com/alxtikhonov/perf_doctor/compare/v1.1.2...HEAD
[1.1.2]: https://github.com/alxtikhonov/perf_doctor/compare/v1.1.1...v1.1.2
[1.1.1]: https://github.com/alxtikhonov/perf_doctor/compare/v1.1.0...v1.1.1
[1.1.0]: https://github.com/alxtikhonov/perf_doctor/compare/v1.0.1...v1.1.0
[1.0.1]: https://github.com/alxtikhonov/perf_doctor/compare/v1.0.0...v1.0.1
[1.0.0]: https://github.com/alxtikhonov/perf_doctor/compare/v0.9.0...v1.0.0
[0.9.0]: https://github.com/alxtikhonov/perf_doctor/compare/v0.8.0...v0.9.0
[0.8.0]: https://github.com/alxtikhonov/perf_doctor/compare/v0.7.0...v0.8.0
[0.7.0]: https://github.com/alxtikhonov/perf_doctor/compare/v0.6.0...v0.7.0
[0.6.0]: https://github.com/alxtikhonov/perf_doctor/compare/v0.5.0...v0.6.0
[0.5.0]: https://github.com/alxtikhonov/perf_doctor/compare/v0.4.0...v0.5.0
[0.4.0]: https://github.com/alxtikhonov/perf_doctor/compare/v0.3.0...v0.4.0
[0.3.0]: https://github.com/alxtikhonov/perf_doctor/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/alxtikhonov/perf_doctor/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/alxtikhonov/perf_doctor/releases/tag/v0.1.0
