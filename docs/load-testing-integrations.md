# Load-testing and metrics integrations

perf-doctor does not run load tests or make infrastructure changes. It reads
the artifacts and metrics produced by tools you already run, aligns them on
one time grid, and diagnoses scaling limits from the combined view.

## At a glance

| Source | Supported input | Config value | Parser / collector |
|---|---|---|---|
| Locust | `--csv --csv-full-history` stats-history CSV | `load_test.format: locust_csv` | `LocustCsvParser` |
| k6 | `--out json=<file>` newline-delimited JSON (`Point` events) | `load_test.format: k6_json` | `K6JsonParser` |
| Prometheus | HTTP `/api/v1/query_range` | `prometheus` section with named queries | `PrometheusCollector` |

The tool reads files only; it never connects to a load generator or changes
the system under test.

## Locust

Produce a stats-history file with Locust's CSV output and full history:

```bash
locust -f locustfile.py --headless \
  -u 200 -r 10 -t 15m \
  --csv results/locust --csv-full-history
```

This writes `results/locust_stats_history.csv` (plus other CSV files that
perf-doctor does not need). Point the config at the history file:

```yaml
project_name: checkout-service

load_test:
  format: locust_csv
  path: ./results/locust_stats_history.csv
```

Parser details:

- Only rows with `Name == "Aggregated"` are used; per-endpoint rows are
  ignored in v1.
- Required columns: `Timestamp`, `User Count`, `Name`, `Requests/s`,
  `Failures/s`. If present, `50%`, `90%`, `95%`, and `99%` response-time
  columns become `latency_p50_ms` … `latency_p99_ms`.
- `Timestamp` is interpreted as Unix seconds and converted to UTC.
  `error_rate` is `Failures/s ÷ Requests/s` (0 when requests/s is 0).
- Column names are assumed to be the English defaults.

## k6

Use k6's JSON output, not its end-of-test summary:

```bash
k6 run --out json=results/k6_results.json loadtest.js
```

Point the config at that file:

```yaml
load_test:
  format: k6_json
  path: ./results/k6_results.json
  bucket_seconds: 5   # optional; bucket width in seconds (default 1)
```

Parser details:

- Reads newline-delimited JSON `Point` events for `http_reqs`,
  `http_req_duration`, `http_req_failed`, and `vus`. Custom metrics are
  ignored in v1; malformed lines are skipped.
- Points are bucketed into `bucket_seconds` buckets, then reduced: `http_reqs`
  count / bucket width → `throughput_rps`; per-bucket percentiles of
  `http_req_duration` → p50/p90/p95/p99; mean `http_req_failed` →
  `error_rate`; last `vus` value → `active_users`.
- `load_test.bucket_seconds` sets the bucket width for the k6 parser: a
  positive integer, default 1. With low request rates, per-bucket percentiles
  from a 1 s bucket can be noisy; a wider bucket gives steadier percentiles.
- The file needs `http_reqs` points or the parser stops with a clear error.

## Prometheus

The optional `prometheus` section maps logical metric names to PromQL
queries:

```yaml
prometheus:
  base_url: http://localhost:9090
  step_seconds: 15            # default: 15, must be > 0
  timeout_seconds: 30         # default: 30, must be > 0
  queries:
    cpu_utilization: 'avg(rate(process_cpu_seconds_total{job="checkout"}[1m]))'
    db_pool_active_connections: 'db_pool_active_connections{job="checkout"}'
    db_pool_wait_time_ms: 'histogram_quantile(0.95, rate(db_pool_wait_time_seconds_bucket{job="checkout"}[1m])) * 1000'
```

How collection works:

- The query window is taken from the load-test results' start and end.
  Aligning both sources on the same window lets the detectors correlate
  metrics with latency.
- Each query is sent to `/api/v1/query_range`; transient HTTP/network errors
  are retried up to three attempts with bounded backoff. Requests are
  sequential, one per query.
- If a query returns multiple label series, samples at the same timestamp
  are summed. Write PromQL that already aggregates (`sum`, `avg`, etc.) for
  predictable results. Non-finite samples (`NaN`, `+Inf`, `-Inf`) are
  dropped.
- If Prometheus is unreachable, `analyze` prints a warning and continues
  with load-test data only. If no `prometheus` section is configured, only
  the load test is analyzed.
- Every metric declared on an architecture component should have a matching
  key in `queries`; `analyze` warns about declared metrics that have no
  query because they can never produce evidence.

### Naming, attribution, and capacities

The architecture section is how metrics become component evidence:

```yaml
architecture:
  components:
    - name: checkout_service
      kind: application
      metrics: [cpu_utilization]
    - name: db_pool
      kind: connection_pool
      depends_on: [postgres]
      metrics: [db_pool_active_connections, db_pool_wait_time_ms]
      metric_capacities:
        db_pool_active_connections: 50
```

- A metric's component is the component that lists it in `metrics`.
- `kind` selects the hypothesis/experiment archetype: connection pool,
  application/CPU, queue consumer, downstream dependency, or a generic
  fallback. Avoid ambiguous kinds if you want a specific archetype.
- Saturation compares values to a declared capacity. If no capacity is
  declared, values are treated as a 0–1 ratio (threshold 0.85 by default).
  For an unbounded metric such as a wait time or lag count, declare a
  capacity or set `analysis.saturation.per_metric_threshold` to a meaningful
  threshold; otherwise "saturation" percentages can exceed 100% and should
  be read as "far above the assumed ratio", not as a capacity limit.
- Trend labels use metric-name heuristics: names containing `lag`, `queue`,
  `depth`, or `backlog` become `queue_growth`; names containing `wait`
  become `wait_time_growth`; `error_rate` becomes `increasing_errors`.
  Everything else becomes a generic `resource_trend`.

## CI and automation

`analyze` returns non-zero when config loading, load-test parsing, or
normalization aborts the command; a Prometheus collection failure is a
warning and the run continues with load-test data only. An inconclusive
diagnosis is a normal, successful result and is reported in the JSON
summary:

```bash
perf-doctor analyze --config perf-doctor.yaml --label ci-baseline \
  --experiments-dir ./experiments --json > analysis-summary.json
perf-doctor experiment show "$(python -c "import json; print(json.load(open('analysis-summary.json'))['experiment_id'])")" \
  --experiments-dir ./experiments --output report.md
```

The JSON summary from `analyze` includes `experiment_id`, `saved_path`,
`is_inconclusive`, `component`, `confidence`, and `primary_hypothesis`.
`compare --json` prints the full `ComparisonResult`, including outcome,
throughput/latency/error-rate deltas, summary text, and the updated baseline
hypothesis status.

A minimal CI job that runs the load test and then the analysis (adapt paths
and runners to your environment):

```yaml
- name: Run load test
  run: k6 run --out json=results/k6_results.json loadtest.js
- name: Diagnose results
  run: |
    perf-doctor analyze --config perf-doctor.yaml --label ci --json \
      > analysis-summary.json
- name: Upload report artifacts
  uses: actions/upload-artifact@v4
  with:
    name: perf-doctor-report
    path: |
      analysis-summary.json
      experiments/**/report.md
```

Example configs are in [`examples/configs/`](../examples/configs), with
annotations in [`examples/configs/full.yaml`](../examples/configs/full.yaml).
