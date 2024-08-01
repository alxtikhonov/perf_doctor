"""Locust CSV parser.

Responsibility
--------------
Parse Locust's ``--csv`` stats-history export into a
:class:`~perf_doctor.timeseries.model.WorkloadDataset`.

Input model
-----------
The ``*_stats_history.csv`` file Locust writes when run with
``--csv=<prefix> --csv-full-history``. Relevant columns:
``Timestamp, User Count, Type, Name, Requests/s, Failures/s, 50%, 66%, 75%,
80%, 90%, 95%, 98%, 99%, 99.9%, 99.99%, 100%``. Locust emits one row per
endpoint per reporting interval *plus* one row per interval with
``Name == "Aggregated"``, which is the whole-test summary. We only use the
aggregated rows -- per-endpoint breakdown is out of scope for v1.

Output model
------------
:class:`~perf_doctor.timeseries.model.WorkloadDataset` with
``throughput_rps``, ``latency_ms`` (p50/p90/p95/p99), ``error_rate`` and
``active_users``.

Algorithm
---------
1. Read the CSV with pandas.
2. Filter to ``Name == "Aggregated"`` rows.
3. Convert the ``Timestamp`` column (unix seconds) to UTC datetimes.
4. Map percentile columns to a fixed subset (50/90/95/99) -- enough for
   plateau/inflection analysis without carrying every percentile Locust
   reports.
5. Compute ``error_rate = Failures/s / Requests/s`` (0 when throughput is 0).

Limitations
-----------
- Assumes English column headers (Locust's default locale).
- Per-endpoint breakdowns are discarded; a future version may expose them
  for endpoint-level drill-down.
- Locust reports response times in milliseconds already; no unit conversion
  is needed, but this is a format assumption, not a computed fact.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from perf_doctor.ingestion.loadtest.base import LoadTestParseError, LoadTestParser
from perf_doctor.timeseries.model import TimeSeries, WorkloadDataset

_PERCENTILE_COLUMNS = {"p50": "50%", "p90": "90%", "p95": "95%", "p99": "99%"}
_REQUIRED_COLUMNS = {"Timestamp", "User Count", "Name", "Requests/s", "Failures/s"}


class LocustCsvParser(LoadTestParser):
    format_name = "locust_csv"

    def parse(self, path: str | Path) -> WorkloadDataset:
        p = Path(path)
        if not p.exists():
            raise LoadTestParseError(f"Locust CSV file not found: {p}")

        try:
            df = pd.read_csv(p)
        except Exception as exc:  # pragma: no cover - defensive
            raise LoadTestParseError(f"Could not read Locust CSV {p}: {exc}") from exc

        missing = _REQUIRED_COLUMNS - set(df.columns)
        if missing:
            raise LoadTestParseError(
                f"Locust CSV {p} is missing expected columns: {sorted(missing)}"
            )

        aggregated = df[df["Name"] == "Aggregated"].copy()
        if aggregated.empty:
            raise LoadTestParseError(
                f"Locust CSV {p} has no 'Aggregated' rows; is --csv-full-history enabled?"
            )

        aggregated["_ts"] = pd.to_datetime(aggregated["Timestamp"], unit="s", utc=True)
        aggregated = aggregated.sort_values("_ts")

        throughput = pd.Series(
            aggregated["Requests/s"].to_numpy(dtype=float),
            index=pd.DatetimeIndex(aggregated["_ts"]),
            name="throughput_rps",
        )

        requests_per_s = aggregated["Requests/s"].to_numpy(dtype=float)
        failures_per_s = aggregated["Failures/s"].to_numpy(dtype=float)
        error_rate_values = _safe_divide(failures_per_s, requests_per_s)
        error_rate = pd.Series(
            error_rate_values, index=pd.DatetimeIndex(aggregated["_ts"]), name="error_rate"
        )

        active_users = pd.Series(
            aggregated["User Count"].to_numpy(dtype=float),
            index=pd.DatetimeIndex(aggregated["_ts"]),
            name="active_users",
        )

        latency_ms: dict[str, TimeSeries] = {}
        for label, col in _PERCENTILE_COLUMNS.items():
            if col not in aggregated.columns:
                continue
            series = pd.Series(
                aggregated[col].to_numpy(dtype=float),
                index=pd.DatetimeIndex(aggregated["_ts"]),
                name=label,
            )
            latency_ms[label] = TimeSeries.from_pandas(
                series, name=f"latency_{label}", unit="ms", source="load_test"
            )

        return WorkloadDataset(
            source_format="locust_csv",
            throughput_rps=TimeSeries.from_pandas(
                throughput, name="throughput_rps", unit="rps", source="load_test"
            ),
            latency_ms=latency_ms,
            error_rate=TimeSeries.from_pandas(
                error_rate, name="error_rate", unit="ratio", source="load_test"
            ),
            active_users=TimeSeries.from_pandas(
                active_users, name="active_users", unit="count", source="load_test"
            ),
        )


def _safe_divide(numerator: np.ndarray, denominator: np.ndarray) -> np.ndarray:
    with np.errstate(divide="ignore", invalid="ignore"):
        result = np.where(denominator > 0, numerator / denominator, 0.0)
    return result
