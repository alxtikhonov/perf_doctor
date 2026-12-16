# perf-doctor

[![CI](https://github.com/alxtikhonov/perf_doctor/actions/workflows/ci.yml/badge.svg)](https://github.com/alxtikhonov/perf_doctor/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-blue.svg)](pyproject.toml)

**AI-assisted performance diagnostics for distributed systems load tests.**

perf-doctor reads your load-test results together with your infrastructure
and application metrics, figures out *where* the system stops scaling,
gathers evidence for *why*, and tells you the smallest next experiment that
would confirm or kill that theory. It is not a chatbot wrapper around your
metrics: the core analysis is a deterministic statistics engine that works
completely on its own. AI is an optional, tightly-bounded interpretive
layer on top.

```
perf-doctor demo db_pool_exhaustion
```

runs the whole pipeline against a built-in synthetic dataset in a couple of
seconds -- no config, no Prometheus, no load test required. That's the
fastest way to see what it does.

## Why this exists

Load-test post-mortems tend to go one of two ways: someone eyeballs a
Grafana dashboard and declares "it's the database" based on a CPU graph
that happened to be high, or a well-meaning script feeds raw metrics into
an LLM and gets back a confident-sounding paragraph with no way to check
whether it's actually grounded in the data. perf-doctor is an attempt to do
neither:

- **High utilization alone is never treated as sufficient evidence.**
  perf-doctor requires multiple *independent* signals -- a throughput
  plateau, a latency inflection, sustained saturation, queue or wait-time
  growth, a strong correlation, rising errors, or the *absence* of
  saturation in competing components -- before it will name a primary
  bottleneck. One hot CPU graph is not a diagnosis.
- **Everything is a hypothesis until an experiment says otherwise.**
  perf-doctor never reports "the bottleneck is X" as settled fact. Every
  result comes with its supporting evidence, its contradictory or missing
  evidence, ranked alternatives, a confidence level, and a concrete next
  experiment -- with the variables to hold constant and the outcome that
  would prove it right or wrong.
- **AI never gets to invent facts.** When enabled, the AI layer receives
  only the same bounded, structured evidence the rule engine itself
  computed -- never raw time series -- and its structured output is
  validated in code against that evidence before being accepted. A
  hallucinated component or a fabricated correlation is rejected, not
  trusted. See [`docs/ai-provider.md`](docs/ai-provider.md).
- **It works with zero AI.** `perf-doctor analyze --no-ai` runs the full
  pipeline -- parsing, normalization, statistical analysis, evidence,
  diagnosis, report -- with no network calls and no API key. AI, when you
  turn it on, refines the narrative and can pick among the rule engine's
  own candidates; it is never the only source of a finding.

## The pipeline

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
                                                        AI Analysis  ── grounded against
                                                                │        the same evidence
                                                                ▼
                                                     Engineering Hypothesis
                                                                │
                                                                ▼
                                                Recommended Validation Experiment
```

Everything left of "Rule-Based Diagnosis" is pure numeric analysis
(NumPy/SciPy/pandas). Nothing left of that box knows or cares whether AI is
enabled. See [`docs/architecture.md`](docs/architecture.md) for the
module-by-module breakdown.

## Install

Requires Python 3.12+.

```bash
pip install -e ".[dev]"   # from a checkout, editable install with dev/test deps
```

(perf-doctor is not yet published to PyPI; install from a checkout for now.
See [CHANGELOG.md](CHANGELOG.md) for release history.)

## Quickstart

Try it with zero setup:

```bash
perf-doctor demo db_pool_exhaustion
perf-doctor demo cpu_saturation
perf-doctor demo kafka_consumer_saturation
perf-doctor demo slow_downstream_dependency
perf-doctor demo inconclusive   # perf-doctor also has to be willing to say "not sure yet"
```

Against real data, write a project config (see
[`examples/configs/full.yaml`](examples/configs/full.yaml) for every
option, annotated):

```yaml
project_name: checkout-service

load_test:
  format: locust_csv          # or k6_json
  path: ./results/locust_stats_history.csv

prometheus:
  base_url: http://localhost:9090
  queries:
    cpu_utilization: 'avg(rate(process_cpu_seconds_total{job="checkout"}[1m]))'
    db_pool_active_connections: 'db_pool_active_connections{job="checkout"}'

architecture:
  components:
    - name: checkout_service
      kind: application
      metrics: [cpu_utilization]
    - name: db_pool
      kind: connection_pool
      metrics: [db_pool_active_connections]
      metric_capacities:
        db_pool_active_connections: 50
```

Then:

```bash
perf-doctor analyze --config perf-doctor.yaml --label baseline
perf-doctor analyze --config perf-doctor.yaml --no-ai   # force deterministic-only, regardless of config
perf-doctor experiment list
perf-doctor experiment show <experiment-id>
```

After acting on the recommended experiment (e.g. bumping the pool size) and
re-running the load test:

```bash
perf-doctor analyze --config perf-doctor.yaml --label after-pool-increase
perf-doctor compare <baseline-id> <candidate-id>
```

`compare` tells you whether the outcome **validated**, **refuted**, or left
**unresolved** the original hypothesis -- and updates its recorded status
accordingly.

## Supported inputs

| Load test | Format |
|---|---|
| [Locust](https://locust.io) | `--csv --csv-full-history` stats history CSV |
| [k6](https://k6.io) | `--out json=results.json` newline-delimited JSON |

| Metrics | Source |
|---|---|
| Prometheus | HTTP `query_range` API |

More formats are plausible future additions; see
[`docs/architecture.md`](docs/architecture.md#extensibility) for where they
would plug in. Out of scope for this project, deliberately: a web UI, a
built-in load generator, and any form of automated infrastructure changes.
perf-doctor tells you what to try next; it doesn't try it for you.

## Documentation

- [`docs/architecture.md`](docs/architecture.md) — the pipeline, module by
  module, with responsibilities/inputs/outputs/limitations for each stage.
- [`docs/evidence-model.md`](docs/evidence-model.md) — what counts as
  evidence, how signals become evidence items, and the AI visibility
  boundary.
- [`docs/rules.md`](docs/rules.md) — how the rule-based diagnosis engine
  scores candidate components and decides when it doesn't know yet.
- [`docs/ai-provider.md`](docs/ai-provider.md) — the `AIProvider`
  abstraction, the strict output contract, and grounding validation.

## FAQ

**Isn't this just an LLM wrapper?**
No. The deterministic pipeline (parsing, normalization, statistical
detection, evidence, rule-based diagnosis) is the entire product with AI
turned off, and it's what the AI layer itself is bounded by when AI is
on. See `perf-doctor analyze --no-ai` and
[`docs/architecture.md`](docs/architecture.md).

**Why not just ask an LLM to look at my Grafana dashboards?**
Because "the CPU graph looks high" is not evidence of a bottleneck on its
own, and an LLM handed raw dashboards has no way to know that, or to tell
you what would prove it wrong. perf-doctor's rule engine requires multiple
independent signals before naming a bottleneck, and every hypothesis comes
with a concrete next experiment -- see [`docs/rules.md`](docs/rules.md).

**Does perf-doctor make infrastructure changes for me?**
No, and it won't. It recommends the smallest next experiment; you decide
whether and how to run it.

**Can I use it without any AI provider at all?**
Yes -- that's the default. `ai.enabled` is `false` unless you turn it on.

## Development

```bash
pip install -e ".[dev]"
pytest
ruff check src tests
ruff format src tests
mypy src/perf_doctor
```

See [`CONTRIBUTING.md`](CONTRIBUTING.md).

## License

[MIT](LICENSE)
