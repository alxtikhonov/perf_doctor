from __future__ import annotations

from perf_doctor.ai.factory import build_ai_provider
from perf_doctor.ai.null_provider import NullAIProvider
from perf_doctor.ai.openai_compatible import OpenAICompatibleProvider
from perf_doctor.config.models import AIConfig


def test_disabled_returns_null_provider() -> None:
    provider = build_ai_provider(AIConfig(enabled=False))
    assert isinstance(provider, NullAIProvider)


def test_null_provider_selected_explicitly() -> None:
    provider = build_ai_provider(AIConfig(enabled=True, provider="null"))
    assert isinstance(provider, NullAIProvider)


def test_openai_compatible_provider_built_from_config(monkeypatch) -> None:
    monkeypatch.setenv("TEST_AI_KEY", "sk-test-123")
    config = AIConfig(
        enabled=True,
        provider="openai_compatible",
        base_url="http://localhost:8000/v1",
        model="local-model",
        api_key_env="TEST_AI_KEY",
    )
    provider = build_ai_provider(config)
    assert isinstance(provider, OpenAICompatibleProvider)
    assert provider.base_url == "http://localhost:8000/v1"
    assert provider.model == "local-model"


def test_openai_compatible_without_api_key_env_still_builds() -> None:
    config = AIConfig(
        enabled=True,
        provider="openai_compatible",
        base_url="http://localhost:8000/v1",
        model="local-model",
    )
    provider = build_ai_provider(config)
    assert isinstance(provider, OpenAICompatibleProvider)
