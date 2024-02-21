"""Ingestion: turns raw load-test output and Prometheus data into the
common internal time-series model. This is the only layer that is allowed
to know about source-specific formats.
"""
