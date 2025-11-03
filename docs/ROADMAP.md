# Roadmap

Rough, not a promise. Opened for discussion in issues before any of these
are started.

## Likely
- Additional load-test format: Gatling.
- Per-endpoint (not just aggregate) breakdown for Locust/k6 parsers.
- A `perf-doctor init` command scaffolding a starter project config.

## Under consideration
- Additional metrics backends beyond Prometheus (e.g. CloudWatch,
  Datadog) behind the existing `MetricsCollector` interface.
- Multi-cause hypotheses (today: one primary + ranked alternatives).

## Explicitly out of scope
See the README -- no web UI, no built-in load generator, no automated
infrastructure changes. These are deliberate boundaries, not gaps waiting
to be filled.
