"""AI provider interface.

Responsibility
--------------
Define the contract every AI backend must implement, so perf-doctor is
never coupled to a specific LLM vendor or API shape. Swapping providers
(local model server, hosted API, a test double) never touches any other
module.

Input model
-----------
:class:`~perf_doctor.ai.schema.AIAnalysisRequest` -- the bounded package of
evidence, deterministic diagnosis, and architecture context that is *all*
an AI provider is ever allowed to see. It contains no raw time series.

Output model
------------
:class:`~perf_doctor.diagnosis.hypothesis.Hypothesis` with
``produced_by="ai"`` -- the exact same schema the rule engine itself
produces, so nothing downstream (reports, experiment storage, comparisons)
needs to know whether a hypothesis came from AI or not.

Limitations
-----------
Implementations are responsible for their own structured-output enforcement
and grounding validation (see ``perf_doctor.ai.grounding``) before
returning -- this base class does not do that for you, though
``OpenAICompatibleProvider`` shows the expected pattern.
"""

from __future__ import annotations

from abc import ABC, abstractmethod

from perf_doctor.ai.schema import AIAnalysisRequest
from perf_doctor.diagnosis.hypothesis import Hypothesis


class AIProvider(ABC):
    @abstractmethod
    def generate_hypothesis(self, request: AIAnalysisRequest) -> Hypothesis:
        """Produce a single, schema-valid, grounded Hypothesis."""
        raise NotImplementedError
