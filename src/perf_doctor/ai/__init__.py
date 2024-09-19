"""Optional AI analysis layer.

Nothing in this package is required for perf-doctor to work --
`perf-doctor analyze --no-ai` never imports it. When enabled, it takes the
*already-computed* evidence and deterministic diagnosis and asks an LLM to
refine the narrative and pick among the rule engine's own candidates; it is
never given raw time series, and its structured output is validated against
the evidence bundle before being accepted (see ``perf_doctor.ai.grounding``).
"""
