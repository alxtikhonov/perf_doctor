"""Evidence layer: turns raw analysis signals into a compact, structured,
architecture-aware bundle of factual observations.

This is the boundary the AI layer is allowed to see past. Nothing upstream
of here (raw time series, full DataFrames) is ever handed to an AI
provider -- only what lands in :class:`~perf_doctor.evidence.model.EvidenceBundle`.
"""
