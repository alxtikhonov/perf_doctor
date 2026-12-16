# Bottleneck detection example

This walkthrough reads the real output of the built-in
`db_pool_exhaustion` demo ([`sample-report.md`](sample-report.md)) and shows
how the deterministic engine turns evidence into a ranked hypothesis. The
full rule specification is in [`docs/rules.md`](../docs/rules.md); the
evidence categories are defined in
[`docs/evidence-model.md`](../docs/evidence-model.md).

## What the demo run produced

Command:

```bash
perf-doctor demo db_pool_exhaustion
```

The report's primary hypothesis was:

> **The 'db_pool' connection pool is exhausted under load, and requests are
> queuing for a connection rather than being processed -- this, not raw
> compute capacity, is limiting throughput.**
>
> Confidence: high (0.95) · Produced by: `rule_engine` · Status: `hypothesis`

## Evidence behind the attribution

The evidence table in [`sample-report.md`](sample-report.md) mixes three
kinds of signals. None is treated as conclusive on its own.

1. **System-level shape.** Throughput plateaued near **111.1 rps** once load
   reached approximately **167** active users (growth rate dropped to 5% of
   its earlier rate). Latency p95 inflected upward around load level
   **124**, rising from about **49 ms** to **116 ms**. Error rate also
   trended upward.
2. **Evidence pointing at `db_pool`.** `db_pool_active_connections` stayed
   at or above 85% of its declared capacity (50) for 67% of the window, and
   `db_pool_wait_time_ms` showed an increasing trend (relative change
   ~399%, p=8.52e-18) alongside strong correlations with latency p95
   (Pearson r=0.99, Spearman rho=0.75 for the wait metric).
3. **Elimination evidence.** `checkout_service` CPU utilization did **not**
   show sustained saturation (peak 51%, saturated for 0% of the window),
   even though its CPU metric correlates with latency (Pearson r=0.87,
   Spearman rho=0.97). Correlation alone is not attribution.

## Why `db_pool` wins over the CPU alternative

The rule engine only considers a component a candidate when it has at least
one **direct** evidence category tied to that component: `saturation`,
`queue_growth`, `wait_time_growth`, or `strong_correlation`. It then scores
candidates by counting independent categories; system-level plateau,
inflection, and errors corroborate a candidate but cannot create one.

In this run:

- `db_pool` has direct saturation, wait-time growth, and strong correlation
  evidence, plus the corroborating system-level signals and elimination
  evidence from `checkout_service`. It clears the default requirement of at
  least two independent categories and is promoted with **high** confidence.
- `checkout_service` also appears, but as an **alternative hypothesis**
  (`confidence: medium`, score 4 per the report) — it has a strong
  correlation with latency, while the saturation signal on it is an
  *absence* of saturation. It is kept visible rather than discarded.

The engine never turns "CPU utilization was somewhat high" or a single
correlation into a root cause. Both the supporting evidence and the
contradictory/missing evidence (`No 'queue_growth' evidence observed for
'db_pool'`) are printed.

## The next experiment is part of the result

The report ends with a concrete, falsifiable experiment: increase the
`db_pool` max size by a fixed increment (for example +50%) while holding
the load profile, code, query patterns, database sizing, duration, and
environment constant.

- If throughput scales past the previous plateau and the latency inflection
  shifts higher, the hypothesis is supported.
- If throughput plateaus at roughly the same point, the hypothesis is
  wrong and the limiting resource is elsewhere.

Only running that load test and comparing the new experiment against this
baseline with `perf-doctor compare <baseline-id> <candidate-id>` can move
the hypothesis status beyond `hypothesis`.

## Contrast: when there is no bottleneck to name

The built-in `inconclusive` scenario reports no primary component and low
confidence (0.10), with contradictory/missing evidence:

- No throughput plateau was observed across the tested load range.
- No latency inflection was observed across the tested load range.
- No declared component showed sustained resource saturation.

Its recommended next step is to extend the load test or fix missing
instrumentation — not to guess. "I don't know yet" is an explicit outcome
of the rule engine, not an error.

## Reproduce this example

```bash
perf-doctor demo db_pool_exhaustion
perf-doctor demo inconclusive
```

On a legacy Windows console that cannot encode Unicode, run with
`$env:PYTHONUTF8 = "1"` (PowerShell) or `PYTHONUTF8=1` in your shell.
See [`docs/examples.md`](../docs/examples.md) for the full demo dataset
details.
