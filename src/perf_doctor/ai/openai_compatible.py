"""OpenAI-compatible chat completions AI provider.

Responsibility
--------------
Implement :class:`~perf_doctor.ai.provider.AIProvider` against any backend
that speaks the widely-adopted "OpenAI-compatible" chat completions HTTP
API -- this covers OpenAI itself, many self-hosted inference servers
(vLLM, LM Studio, Ollama's compatibility endpoint, etc.), and most LLM
gateway/proxy products. This is deliberately the *only* concrete network
-calling provider perf-doctor ships, precisely to avoid vendor lock-in:
anything speaking this API works without a new provider class.

Input model
-----------
:class:`~perf_doctor.ai.schema.AIAnalysisRequest`.

Output model
------------
:class:`~perf_doctor.diagnosis.hypothesis.Hypothesis` with
``produced_by="ai"``.

Algorithm
---------
1. Build chat messages via :mod:`perf_doctor.ai.prompt`.
2. POST to ``{base_url}/chat/completions``.
3. Parse the response content as JSON, strict: strip an accidental
   markdown code fence if present, then ``json.loads``.
4. Validate against :class:`~perf_doctor.ai.schema.AIHypothesisPayload`
   (shape) and then :func:`perf_doctor.ai.grounding.validate_grounding`
   (facts).
5. On *either* failure, retry once with an additional message telling the
   model exactly what was wrong (the parsed error text) and asking it to
   correct its previous answer. On a second failure, raise
   :class:`~perf_doctor.ai.errors.AIProviderError` -- perf-doctor never
   silently falls back to a degraded or fabricated result.

Limitations
-----------
- Synchronous, single request per hypothesis generation (no streaming).
- Assumes the backend's response places the model's answer at
  ``choices[0].message.content`` as a plain string, which is the standard
  shape but not universally guaranteed for every self-hosted server.
- Two attempts total (one retry) is a deliberate, small bound -- this is
  meant to correct trivial formatting slips, not to iteratively negotiate
  with an uncooperative model.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime

import httpx
from pydantic import ValidationError

from perf_doctor.ai.errors import AIProviderError, UngroundedAIOutputError
from perf_doctor.ai.grounding import validate_grounding
from perf_doctor.ai.prompt import build_messages
from perf_doctor.ai.provider import AIProvider
from perf_doctor.ai.schema import AIAnalysisRequest, AIHypothesisPayload
from perf_doctor.diagnosis.hypothesis import Hypothesis

_MAX_ATTEMPTS = 2


class OpenAICompatibleProvider(AIProvider):
    def __init__(
        self,
        base_url: str,
        model: str,
        api_key: str | None = None,
        timeout_seconds: float = 60.0,
        client: httpx.Client | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model
        headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
        self._client = client or httpx.Client(timeout=timeout_seconds, headers=headers)

    def generate_hypothesis(self, request: AIAnalysisRequest) -> Hypothesis:
        messages = build_messages(request)
        last_error: str | None = None

        for _attempt in range(_MAX_ATTEMPTS):
            if last_error is not None:
                messages = [
                    *messages,
                    {
                        "role": "user",
                        "content": (
                            "Your previous response was invalid: "
                            f"{last_error}\n"
                            "Respond again with exactly one corrected JSON object, "
                            "still following all the rules above."
                        ),
                    },
                ]

            content = self._call_api(messages, request.max_output_tokens)

            try:
                payload = self._parse(content)
                validate_grounding(payload, request.evidence, request.architecture)
            except (json.JSONDecodeError, ValidationError, UngroundedAIOutputError) as exc:
                last_error = str(exc)
                continue

            return _to_hypothesis(payload)

        raise AIProviderError(
            f"AI provider returned invalid or ungrounded output after {_MAX_ATTEMPTS} "
            f"attempts. Last error: {last_error}"
        )

    def _call_api(self, messages: list[dict[str, str]], max_tokens: int) -> str:
        try:
            response = self._client.post(
                f"{self.base_url}/chat/completions",
                json={
                    "model": self.model,
                    "messages": messages,
                    "max_tokens": max_tokens,
                    "temperature": 0.1,
                },
            )
            response.raise_for_status()
            data = response.json()
            return str(data["choices"][0]["message"]["content"])
        except (httpx.HTTPError, KeyError, IndexError, ValueError) as exc:
            raise AIProviderError(f"AI provider request failed: {exc}") from exc

    @staticmethod
    def _parse(content: str) -> AIHypothesisPayload:
        text = content.strip()
        if text.startswith("```"):
            text = text.strip("`")
            if text.startswith("json"):
                text = text[4:]
        data = json.loads(text)
        return AIHypothesisPayload.model_validate(data)

    def close(self) -> None:
        self._client.close()


def _to_hypothesis(payload: AIHypothesisPayload) -> Hypothesis:
    return Hypothesis(
        generated_at=datetime.now(tz=UTC),
        component=payload.component,
        primary_hypothesis=payload.primary_hypothesis,
        rationale=payload.rationale,
        supporting_evidence_categories=payload.supporting_evidence_categories,
        contradictory_or_missing_evidence=payload.contradictory_or_missing_evidence,
        alternative_hypotheses=payload.alternative_hypotheses,
        confidence=payload.confidence,
        confidence_score=payload.confidence_score,
        recommended_experiment=payload.recommended_experiment,
        produced_by="ai",
    )
