# Examples

- `configs/minimal.yaml` — the smallest valid project config.
- `configs/full.yaml` — a realistic config for a checkout service with a
  connection pool, a downstream payments dependency, and an optional AI
  pass, annotated throughout.
- `configs/k6.yaml` — the minimal shape, configured for a k6 NDJSON output
  instead of Locust.
- `sample-report.md` — the verbatim Markdown report saved by actually
  running `perf-doctor demo db_pool_exhaustion` (experiment
  `20261216T084010-demo`, generated 2026-12-16 with Python 3.12.10). No
  numbers were edited. On a legacy Windows console, set `PYTHONUTF8=1`
  before running the demo.
- `bottleneck-detection.md` — a guided reading of that report showing why
  the rule engine attributes the bottleneck to `db_pool` and keeps the CPU
  hypothesis as a visible alternative.

The analysis results screenshot is at
`../assets/screenshots/analysis-results.png`; it was rendered from
`sample-report.md` and captured with headless Chrome.

Sample Locust CSV and k6 NDJSON fixtures used by the test suite live under
`tests/fixtures/` if you want to see the exact shape each parser expects.

Try the tool without any of these first, though:

```bash
perf-doctor demo db_pool_exhaustion
```

runs a full analysis against a built-in synthetic dataset with zero setup.

For scenario-by-scenario demo dataset details, config walkthroughs, and the
full load-test → diagnosis → experiment flow, see
[`../docs/examples.md`](../docs/examples.md). For Locust, k6, and Prometheus
integration specifics, see
[`../docs/load-testing-integrations.md`](../docs/load-testing-integrations.md).
