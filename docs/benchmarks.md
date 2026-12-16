# Performance Benchmarks

This page records a reproducible, end-to-end timing benchmark of the five
built-in demo scenarios. It measures the tool itself, not a real production
system under test, and it is the source for the headline table in the README.

## What is measured

Each sample is a fresh child process running:

```bash
python -m perf_doctor.cli.main demo <scenario> --experiments-dir <temp-dir>
```

so the wall-clock time includes interpreter startup and imports, synthetic
dataset generation, time normalization, all five deterministic detectors,
evidence building, rule-based diagnosis, Markdown report rendering, and
experiment persistence. Output is captured and discarded. One untimed warm-up
run precedes seven timed runs per scenario.

## Environment

| Item | Value |
|---|---|
| perf-doctor | 1.1.2 |
| Python | 3.12.10 |
| OS | Windows 11 (10.0.26300) |
| CPU | AMD Ryzen AI 7 445 (6 cores / 12 logical processors) |
| Run date | 2026-12-16 |
| Raw results | [`docs/benchmark-results.json`](benchmark-results.json) |

## Results

Seven timed runs per scenario, after one warm-up; milliseconds per fresh
process.

| Scenario | Median | Min | Max | Std. dev. |
|---|---:|---:|---:|---:|
| `db_pool_exhaustion` | 5078.1 ms | 3804.9 ms | 7628.1 ms | 1389.3 ms |
| `cpu_saturation` | 3614.8 ms | 3235.7 ms | 4266.7 ms | 354.7 ms |
| `kafka_consumer_saturation` | 4641.7 ms | 3106.4 ms | 5262.2 ms | 688.7 ms |
| `slow_downstream_dependency` | 4951.5 ms | 3675.8 ms | 6672.3 ms | 1084.6 ms |
| `inconclusive` | 4081.3 ms | 3706.4 ms | 7398.6 ms | 1299.4 ms |

All five scenarios completed with exit code 0 within roughly 3–8 seconds per
run on this machine. The spread within a scenario was high on the shared
developer machine used for this run, so treat these numbers as an
order-of-magnitude indication of cold-start CLI latency rather than a tight
performance guarantee.

## Reproduce

From a checkout with the project installed (see the README Quick Start):

```bash
python scripts/benchmark_demos.py --runs 7 --json docs/benchmark-results.json
python scripts/benchmark_demos.py --runs 7 --scenarios db_pool_exhaustion inconclusive
```

Run it on an otherwise idle machine for the most stable numbers. The script
writes every demo experiment into a temporary directory that it removes
afterwards, so it does not touch an existing `experiments/` directory.

## Caveats

- Results cover the built-in 90-point synthetic datasets only. They say
  nothing about runtime on large real k6/Locust exports or many Prometheus
  series.
- The benchmark is end-to-end CLI wall time; it does not isolate the
  detector or report-rendering cost.
- Timings depend on Python version, CPU, storage, and load on the machine.
  Re-run the script in your own environment before drawing conclusions.
