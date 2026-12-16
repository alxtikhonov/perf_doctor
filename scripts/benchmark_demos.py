"""Reproducible end-to-end benchmark for perf-doctor's built-in demo scenarios.

Usage (from a checkout with the project installed)::

    python scripts/benchmark_demos.py
    python scripts/benchmark_demos.py --runs 9 --json docs/benchmark-results.json

Methodology
-----------
- Each sample is a fresh child process running the CLI via
  ``python -m perf_doctor.cli.main demo <scenario> ...``, so interpreter
  startup, synthetic data generation, normalization, analysis, evidence and
  rule-based diagnosis, report rendering, and experiment persistence are all
  included in the measured wall-clock time.
- One untimed warm-up run per scenario precedes the timed runs. The reported
  headline number is the median; min/max/mean/stdev are included for context.
- Every run writes into its own fresh temporary directory which is removed
  afterwards, so the repository and any real ``experiments/`` directory are
  never touched.
- Keep the machine otherwise idle for stable numbers. These timings describe
  the demo's 90-point synthetic datasets and a single-process local run; they
  are not a benchmark of real Prometheus or load-test workloads.
"""

from __future__ import annotations

import argparse
import importlib.metadata
import json
import os
import platform
import statistics
import subprocess
import sys
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

SCENARIOS = [
    "db_pool_exhaustion",
    "cpu_saturation",
    "kafka_consumer_saturation",
    "slow_downstream_dependency",
    "inconclusive",
]


def _run_once(scenario: str, experiments_dir: Path) -> float:
    """Run one demo scenario in a fresh process and return elapsed seconds."""
    env = os.environ.copy()
    env.setdefault("PYTHONUTF8", "1")
    env["NO_COLOR"] = "1"
    env["COLUMNS"] = "120"
    cmd = [
        sys.executable,
        "-m",
        "perf_doctor.cli.main",
        "demo",
        scenario,
        "--experiments-dir",
        str(experiments_dir),
    ]
    started = time.perf_counter()
    proc = subprocess.run(cmd, capture_output=True, text=True, env=env, check=False)
    elapsed = time.perf_counter() - started
    if proc.returncode != 0:
        raise RuntimeError(
            f"demo {scenario!r} failed with exit code {proc.returncode}:\n{proc.stderr[-2000:]}"
        )
    return elapsed


def _package_version() -> str:
    try:
        return importlib.metadata.version("perf-doctor")
    except importlib.metadata.PackageNotFoundError:
        return "unknown (perf-doctor not installed in this interpreter)"


def _summarize(samples: list[float]) -> dict[str, float | int]:
    return {
        "runs": len(samples),
        "median_ms": round(statistics.median(samples) * 1000, 1),
        "min_ms": round(min(samples) * 1000, 1),
        "max_ms": round(max(samples) * 1000, 1),
        "mean_ms": round(statistics.mean(samples) * 1000, 1),
        "stdev_ms": round(statistics.stdev(samples) * 1000, 1) if len(samples) > 1 else 0.0,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--runs",
        type=int,
        default=7,
        help="Timed runs per scenario after one warm-up (default: 7).",
    )
    parser.add_argument(
        "--scenarios",
        nargs="+",
        choices=SCENARIOS,
        default=SCENARIOS,
        help="Scenarios to benchmark (default: all five).",
    )
    parser.add_argument(
        "--json",
        type=Path,
        default=None,
        help="Optional path to write the full results as JSON.",
    )
    args = parser.parse_args(argv)
    if args.runs < 1:
        parser.error("--runs must be at least 1")

    results: dict[str, dict[str, float | int]] = {}
    with tempfile.TemporaryDirectory(prefix="perf-doctor-benchmark-") as tmp:
        root = Path(tmp)
        for scenario in args.scenarios:
            warmup_dir = root / f"{scenario}-warmup"
            _run_once(scenario, warmup_dir)
            samples: list[float] = []
            for index in range(args.runs):
                samples.append(_run_once(scenario, root / f"{scenario}-{index}"))
            results[scenario] = _summarize(samples)

    payload: dict[str, Any] = {
        "created_at": datetime.now(tz=UTC).isoformat(),
        "method": {
            "command": "python -m perf_doctor.cli.main demo <scenario> --experiments-dir <temp>",
            "warmup_runs": 1,
            "timed_runs": args.runs,
            "metric": "wall-clock seconds per fresh process; median reported",
        },
        "environment": {
            "perf_doctor": _package_version(),
            "python": platform.python_version(),
            "platform": platform.platform(),
            "machine": platform.machine(),
            "processor": platform.processor(),
        },
        "results": results,
    }

    header = f"{'scenario':<30} {'median':>9} {'min':>9} {'max':>9} {'stdev':>8}"
    print(header)
    print("-" * len(header))
    for scenario, stats in results.items():
        print(
            f"{scenario:<30} {stats['median_ms']:>7.1f}ms {stats['min_ms']:>7.1f}ms "
            f"{stats['max_ms']:>7.1f}ms {stats['stdev_ms']:>6.1f}ms"
        )

    if args.json is not None:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        print(f"\nWrote {args.json}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
