"""Internal time-series data model shared by all ingestion sources.

Everything downstream of ingestion (normalization, analysis, evidence,
diagnosis) works exclusively against the types defined in :mod:`model`.
Parsers for specific formats (Locust CSV, k6 JSON, Prometheus) are the only
places that should know about their respective source formats; everything
else operates on plain :class:`~perf_doctor.timeseries.model.TimeSeries`.
"""
