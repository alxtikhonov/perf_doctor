# perf-doctor report: demo-db_pool_exhaustion

- **Experiment:** `20261216T084010-demo`
- **Analysis window:** 2024-01-01T00:00:00+00:00 → 2024-01-01T00:14:50+00:00
- **Load level proxy:** `active_users`
- **AI analysis:** not used (deterministic only)

## Primary hypothesis

**The 'db_pool' connection pool is exhausted under load, and requests are queuing for a connection rather than being processed -- this, not raw compute capacity, is limiting throughput.**

- **Status:** `hypothesis`
- **Confidence:** high (0.95)
- **Produced by:** rule_engine

Requests waiting for a pooled connection add directly to end-to-end latency without consuming CPU, which produces exactly this pattern: throughput plateaus, latency inflects, and the pool's utilization/wait-time metrics move together with user-facing latency.

## Supporting evidence

| Category | Component | Description | Confidence |
|---|---|---|---|
| throughput_plateau | — | Throughput plateaued near 111.1 rps once load reached approximately 167 (active_users); growth rate dropped to 5% of its earlier rate. | 0.95 |
| latency_inflection | — | latency_p95_ms inflected upward around load level 124, rising from ~49ms to ~116ms. | 0.90 |
| saturation | db_pool | db_pool_active_connections stayed at or above 85% of capacity for 67% of the observed window (peak 100%). | 0.67 |
| saturation | db_pool | db_pool_wait_time_ms stayed at or above 85% of capacity for 80% of the observed window (peak 7990%). | 0.80 |
| absence_of_saturation | checkout_service | cpu_utilization did not show sustained saturation (peak 51%, saturated for 0% of the window). | 1.00 |
| wait_time_growth | db_pool | db_pool_wait_time_ms showed a statistically significant increasing trend over the window (relative change ~399%, p=8.52e-18). | 0.85 |
| increasing_errors | — | error_rate showed a statistically significant increasing trend over the window (relative change ~445%, p=3.46e-11). | 0.73 |
| strong_correlation | db_pool | db_pool_active_connections correlates strongly with latency_p95_ms (Pearson r=0.55, Spearman rho=0.97). | 0.95 |
| strong_correlation | db_pool | db_pool_wait_time_ms correlates strongly with latency_p95_ms (Pearson r=0.99, Spearman rho=0.75). | 0.95 |
| strong_correlation | checkout_service | cpu_utilization correlates strongly with latency_p95_ms (Pearson r=0.87, Spearman rho=0.97). | 0.95 |

## Contradictory or missing evidence

- No 'queue_growth' evidence observed for 'db_pool'.

## Alternative hypotheses

- **The 'checkout_service' service is CPU-bound under load: available compute capacity, not an external dependency, is limiting throughput.** (confidence: medium) — Also crossed the promotion threshold with score 4.

## Recommended next experiment

Increase the 'db_pool' pool's max size by a fixed increment (e.g. +50%) with everything else unchanged, and re-run the same load profile.

**Keep constant:**
- load profile and target throughput/concurrency
- application code and query patterns
- downstream database instance size/class
- test duration and environment

**Metrics to observe:**
- db_pool_active_connections or equivalent pool utilization
- db_pool wait time / queue depth for a connection
- latency p95/p99
- throughput_rps
- database-side CPU/IOPS (to rule out the DB itself)

**If the hypothesis is correct:** Throughput scales past the previous plateau and latency inflection shifts to a higher load level, tracking the new, larger pool size.

**If the hypothesis is wrong:** Throughput plateaus at approximately the same point despite the larger pool, pointing at a different limiting resource (e.g. CPU or the database itself).

---
_This report describes a hypothesis, not a confirmed root cause. Run the recommended experiment and compare against this baseline (`perf-doctor compare`) before treating it as validated._