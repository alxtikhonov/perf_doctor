"""Metrics collector interface.

Responsibility
--------------
Define the contract for pulling time-series metrics from a monitoring
backend over a fixed time window, independent of which backend it is.

Input model
-----------
A time window (start, end) plus a mapping of logical metric name -> backend
specific query (e.g. PromQL).

Output model
------------
:class:`~perf_doctor.timeseries.model.MetricsDataset`.

Limitations
-----------
v1 ships exactly one implementation (Prometheus). The interface is kept
narrow on purpose -- collectors only fetch data, they do not resample or
interpret it.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import datetime

from perf_doctor.timeseries.model import MetricsDataset


class MetricsCollectorError(Exception):
    """Raised when metrics cannot be collected from the backend."""


class MetricsCollector(ABC):
    """Base class for metrics backends (Prometheus, and future backends)."""

    @abstractmethod
    def collect(
        self,
        queries: dict[str, str],
        start: datetime,
        end: datetime,
    ) -> MetricsDataset:
        """Fetch each named query over [start, end] and return a MetricsDataset."""
        raise NotImplementedError
