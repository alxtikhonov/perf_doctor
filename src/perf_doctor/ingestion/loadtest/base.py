"""Load-test parser interface.

Responsibility
--------------
Define the contract every load-test format parser must implement, so the
rest of the pipeline never has to know whether the results came from Locust
or k6.

Input model
-----------
A filesystem path to a load-test results file (format-specific).

Output model
------------
:class:`~perf_doctor.timeseries.model.WorkloadDataset`.

Algorithm
---------
N/A here -- this module only defines the abstract contract. See
``locust_csv.py`` and ``k6_json.py`` for concrete algorithms.

Limitations
-----------
Parsers are expected to be pure functions of the input file: no network
access, no side effects beyond reading the given path.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path

from perf_doctor.timeseries.model import WorkloadDataset


class UnsupportedLoadTestFormatError(Exception):
    """Raised when a requested load-test format has no registered parser."""


class LoadTestParseError(Exception):
    """Raised when a load-test results file cannot be parsed."""


class LoadTestParser(ABC):
    """Base class for all load-test result parsers."""

    format_name: str

    @abstractmethod
    def parse(self, path: str | Path) -> WorkloadDataset:
        """Parse a load-test results file into a :class:`WorkloadDataset`."""
        raise NotImplementedError
