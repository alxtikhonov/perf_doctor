"""No-AI provider.

Responsibility
--------------
Implement the null-object pattern for :class:`~perf_doctor.ai.provider.AIProvider`:
when AI is disabled (the default), the pipeline still calls a "provider",
but this one does no network I/O and simply returns the deterministic rule
engine's own primary hypothesis unchanged.

Why this exists instead of branching in the CLI
--------------------------------------------------
Keeping "AI on" and "AI off" as two implementations of the same interface
means the CLI's ``analyze`` command has exactly one code path, not an
``if config.ai.enabled`` branch duplicated across commands. It also means
``perf-doctor analyze --no-ai`` and a project with ``ai.enabled: false`` in
its config behave identically, by construction, not by convention.

Limitations
-----------
This provider never raises :class:`~perf_doctor.ai.errors.AIProviderError`
-- it cannot fail, by design, since it does nothing but pass a value
through.
"""

from __future__ import annotations

from perf_doctor.ai.provider import AIProvider
from perf_doctor.ai.schema import AIAnalysisRequest
from perf_doctor.diagnosis.hypothesis import DiagnosisResult, Hypothesis


class NullAIProvider(AIProvider):
    def generate_hypothesis(self, request: AIAnalysisRequest) -> Hypothesis:
        return _primary_of(request.deterministic_diagnosis)


def _primary_of(diagnosis: DiagnosisResult) -> Hypothesis:
    primary = diagnosis.primary
    if primary is None:  # pragma: no cover - DiagnosisResult always has >=1 hypothesis
        raise RuntimeError("DiagnosisResult unexpectedly had no hypotheses.")
    return primary
