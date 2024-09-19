"""AI-layer exceptions."""

from __future__ import annotations


class AIProviderError(Exception):
    """Raised when an AI provider fails to produce a usable response, after
    exhausting any built-in retry/self-correction attempts."""


class UngroundedAIOutputError(AIProviderError):
    """Raised when an AI provider's structured output references a
    component or evidence category that does not exist in the evidence
    bundle or architecture context it was given -- i.e. the model invented
    something. See ``perf_doctor.ai.grounding``."""
