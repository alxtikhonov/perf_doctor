"""Normalized dataset -- the aligned workload+metrics bundle that everything
downstream of ingestion actually analyzes.

Responsibility
--------------
Hold a workload frame and a metrics frame that have been resampled to the
same frequency and trimmed to the same time window, plus enough metadata to
serialize/deserialize the bundle for experiment persistence.

Input model
-----------
Produced only by :func:`perf_doctor.timeseries.normalization.normalize`.

Output model
------------
:class:`NormalizedDataset`. ``combined_frame()`` returns a single
``pandas.DataFrame`` with all workload and metric columns aligned on one
``DatetimeIndex`` -- this is what the analysis engine consumes.

Limitations
-----------
This is deliberately not a Pydantic model (DataFrames don't serialize
naturally through Pydantic); ``to_serializable``/``from_serializable``
provide the JSON-safe bridge used by the experiment store.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

import pandas as pd


@dataclass
class NormalizedDataset:
    frequency_seconds: int
    start: datetime
    end: datetime
    workload: pd.DataFrame = field(default_factory=pd.DataFrame)
    metrics: pd.DataFrame = field(default_factory=pd.DataFrame)

    def combined_frame(self) -> pd.DataFrame:
        return pd.concat([self.workload, self.metrics], axis=1)

    def column_names(self) -> list[str]:
        return list(self.workload.columns) + list(self.metrics.columns)

    def to_serializable(self) -> dict[str, Any]:
        def frame_to_records(frame: pd.DataFrame) -> dict[str, list[dict[str, Any]]]:
            out: dict[str, list[dict[str, Any]]] = {}
            for col in frame.columns:
                series = frame[col]
                out[col] = [
                    {"t": idx.isoformat(), "v": None if pd.isna(v) else float(v)}
                    for idx, v in series.items()
                ]
            return out

        return {
            "frequency_seconds": self.frequency_seconds,
            "start": self.start.isoformat(),
            "end": self.end.isoformat(),
            "workload": frame_to_records(self.workload),
            "metrics": frame_to_records(self.metrics),
        }

    @classmethod
    def from_serializable(cls, data: dict[str, Any]) -> NormalizedDataset:
        def records_to_frame(records: dict[str, Any]) -> pd.DataFrame:
            cols: dict[str, pd.Series] = {}
            for name, points in records.items():
                idx = pd.DatetimeIndex([p["t"] for p in points])
                vals = [p["v"] for p in points]
                cols[name] = pd.Series(vals, index=idx, dtype="float64")
            return pd.DataFrame(cols)

        return cls(
            frequency_seconds=data["frequency_seconds"],
            start=datetime.fromisoformat(data["start"]),
            end=datetime.fromisoformat(data["end"]),
            workload=records_to_frame(data.get("workload", {})),
            metrics=records_to_frame(data.get("metrics", {})),
        )
