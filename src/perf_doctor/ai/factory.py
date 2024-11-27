"""AI provider factory.

Responsibility
--------------
Turn an :class:`~perf_doctor.config.models.AIConfig` into a concrete
:class:`~perf_doctor.ai.provider.AIProvider` instance. This is the single
place in the codebase that switches on ``config.ai.provider`` -- everything
else programs against the :class:`~perf_doctor.ai.provider.AIProvider`
interface.

Input model
-----------
:class:`~perf_doctor.config.models.AIConfig`.

Output model
------------
An :class:`~perf_doctor.ai.provider.AIProvider` instance.

Algorithm
---------
- ``enabled=False`` or ``provider="null"`` ->
  :class:`~perf_doctor.ai.null_provider.NullAIProvider`.
- ``provider="openai_compatible"`` ->
  :class:`~perf_doctor.ai.openai_compatible.OpenAICompatibleProvider`,
  reading the API key from the environment variable named in
  ``api_key_env`` (if any is set at all -- some self-hosted backends don't
  require one).

Limitations
-----------
Adding a new provider means adding one branch here plus one new class
implementing :class:`~perf_doctor.ai.provider.AIProvider` -- nothing else
in the codebase needs to change.
"""

from __future__ import annotations

import os

from perf_doctor.ai.null_provider import NullAIProvider
from perf_doctor.ai.openai_compatible import OpenAICompatibleProvider
from perf_doctor.ai.provider import AIProvider
from perf_doctor.config.models import AIConfig


def build_ai_provider(config: AIConfig) -> AIProvider:
    if not config.enabled or config.provider == "null":
        return NullAIProvider()

    if config.provider == "openai_compatible":
        api_key = os.environ.get(config.api_key_env) if config.api_key_env else None
        assert config.base_url is not None  # enforced by AIConfig validator
        assert config.model is not None
        return OpenAICompatibleProvider(
            base_url=config.base_url,
            model=config.model,
            api_key=api_key,
            timeout_seconds=config.request_timeout_seconds,
        )

    raise ValueError(f"Unknown AI provider {config.provider!r}")
