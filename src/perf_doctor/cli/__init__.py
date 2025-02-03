"""Command-line interface. Thin wiring only -- every command delegates to
library code in perf_doctor.{ingestion,timeseries,analysis,evidence,
diagnosis,ai,experiment,report}. Nothing analysis-related is implemented
here.
"""
