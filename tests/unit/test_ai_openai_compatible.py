from __future__ import annotations

import json
from datetime import UTC, datetime

import httpx
import pytest

from perf_doctor.ai.errors import AIProviderError
from perf_doctor.ai.openai_compatible import OpenAICompatibleProvider
from perf_doctor.ai.schema import AIAnalysisRequest
from perf_doctor.config.models import ArchitectureComponent, ArchitectureContext
from perf_doctor.diagnosis.hypothesis import DiagnosisResult, Hypothesis, RecommendedExperiment
from perf_doctor.evidence.model import EvidenceBundle, EvidenceItem

_NOW = datetime(2024, 1, 1, tzinfo=UTC)


def _architecture() -> ArchitectureContext:
    return ArchitectureContext(
        components=[ArchitectureComponent(name="db_pool", kind="connection_pool", metrics=["m"])]
    )


def _evidence() -> EvidenceBundle:
    return EvidenceBundle(
        generated_at=_NOW,
        load_level_source="active_users",
        window_start=_NOW,
        window_end=_NOW,
        items=[
            EvidenceItem(category="throughput_plateau", confidence=0.9, description="d"),
            EvidenceItem(
                category="saturation",
                component="db_pool",
                metric="m",
                confidence=0.9,
                description="d",
            ),
        ],
    )


def _deterministic_diagnosis() -> DiagnosisResult:
    hypothesis = Hypothesis(
        generated_at=_NOW,
        component="db_pool",
        primary_hypothesis="pool exhaustion",
        rationale="r",
        confidence="high",
        confidence_score=0.9,
        recommended_experiment=RecommendedExperiment(
            description="d", expected_result_if_correct="a", expected_result_if_wrong="b"
        ),
    )
    return DiagnosisResult(generated_at=_NOW, hypotheses=[hypothesis])


def _request() -> AIAnalysisRequest:
    return AIAnalysisRequest(
        evidence=_evidence(),
        deterministic_diagnosis=_deterministic_diagnosis(),
        architecture=_architecture(),
    )


def _chat_response(content: str) -> dict:
    return {"choices": [{"message": {"content": content}}]}


_VALID_PAYLOAD = {
    "component": "db_pool",
    "primary_hypothesis": "The db_pool connection pool is exhausted.",
    "rationale": "Saturation and a plateau were observed together.",
    "supporting_evidence_categories": ["throughput_plateau", "saturation"],
    "contradictory_or_missing_evidence": [],
    "alternative_hypotheses": [],
    "confidence": "high",
    "confidence_score": 0.85,
    "recommended_experiment": {
        "description": "Increase pool size.",
        "variables_to_keep_constant": ["load profile"],
        "metrics_to_observe": ["db_pool_active_connections"],
        "expected_result_if_correct": "Throughput rises.",
        "expected_result_if_wrong": "Throughput stays flat.",
    },
}


def test_valid_response_is_accepted() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=_chat_response(json.dumps(_VALID_PAYLOAD)))

    provider = OpenAICompatibleProvider(
        base_url="http://ai.local",
        model="test-model",
        client=httpx.Client(transport=httpx.MockTransport(handler)),
    )
    result = provider.generate_hypothesis(_request())
    assert result.produced_by == "ai"
    assert result.component == "db_pool"
    assert result.confidence == "high"


def test_strips_markdown_code_fences() -> None:
    fenced = "```json\n" + json.dumps(_VALID_PAYLOAD) + "\n```"

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=_chat_response(fenced))

    provider = OpenAICompatibleProvider(
        base_url="http://ai.local",
        model="test-model",
        client=httpx.Client(transport=httpx.MockTransport(handler)),
    )
    result = provider.generate_hypothesis(_request())
    assert result.component == "db_pool"


def test_retries_once_on_invalid_json_then_succeeds() -> None:
    call_count = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        call_count["n"] += 1
        if call_count["n"] == 1:
            return httpx.Response(200, json=_chat_response("not valid json at all"))
        return httpx.Response(200, json=_chat_response(json.dumps(_VALID_PAYLOAD)))

    provider = OpenAICompatibleProvider(
        base_url="http://ai.local",
        model="test-model",
        client=httpx.Client(transport=httpx.MockTransport(handler)),
    )
    result = provider.generate_hypothesis(_request())
    assert call_count["n"] == 2
    assert result.component == "db_pool"


def test_raises_after_exhausting_retries_on_persistent_invalid_output() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=_chat_response("still not json"))

    provider = OpenAICompatibleProvider(
        base_url="http://ai.local",
        model="test-model",
        client=httpx.Client(transport=httpx.MockTransport(handler)),
    )
    with pytest.raises(AIProviderError):
        provider.generate_hypothesis(_request())


def test_raises_on_ungrounded_component_after_retries() -> None:
    ungrounded_payload = dict(_VALID_PAYLOAD, component="made_up_component")

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=_chat_response(json.dumps(ungrounded_payload)))

    provider = OpenAICompatibleProvider(
        base_url="http://ai.local",
        model="test-model",
        client=httpx.Client(transport=httpx.MockTransport(handler)),
    )
    with pytest.raises(AIProviderError, match="made_up_component"):
        provider.generate_hypothesis(_request())


def test_http_error_raises_provider_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, json={"error": "boom"})

    provider = OpenAICompatibleProvider(
        base_url="http://ai.local",
        model="test-model",
        client=httpx.Client(transport=httpx.MockTransport(handler)),
    )
    with pytest.raises(AIProviderError):
        provider.generate_hypothesis(_request())
