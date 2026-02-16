# Examples

- `configs/minimal.yaml` — the smallest valid project config.
- `configs/full.yaml` — a realistic config for a checkout service with a
  connection pool, a downstream payments dependency, and an optional AI
  pass, annotated throughout.

Sample Locust CSV and k6 NDJSON fixtures used by the test suite live under
`tests/fixtures/` if you want to see the exact shape each parser expects.

Try the tool without any of these first, though:

```bash
perf-doctor demo db_pool_exhaustion
```

runs a full analysis against a built-in synthetic dataset with zero setup.
