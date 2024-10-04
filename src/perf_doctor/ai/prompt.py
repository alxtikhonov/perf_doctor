"""Prompt construction for AI providers.

Responsibility
--------------
Turn an :class:`~perf_doctor.ai.schema.AIAnalysisRequest` into the exact
text sent to a language model: a system prompt that states the rules, and a
user message containing the bounded, structured evidence payload as JSON.

Why JSON-in-a-prompt instead of raw series
--------------------------------------------
Every number the model sees here is already a computed statistic (a
saturation fraction, a correlation coefficient, a p-value) produced by the
deterministic analysis engine -- never a time-series sample. This is the
literal implementation of "AI must never receive raw unbounded time-series
data when structured evidence is available": there is no code path in this
module that could accept a ``pandas.Series`` even if someone tried to pass
one in, because :class:`~perf_doctor.ai.schema.AIAnalysisRequest` doesn't
have a field for it.

System prompt content
----------------------
The system prompt is explicit, not just polite phrasing: it lists every
architecture component and evidence category by name and instructs the
model to (a) never invent metrics, components, correlations, or saturation
beyond what's listed, (b) always frame its output as a hypothesis, never a
fact, (c) return exactly one JSON object matching the given schema, with no
prose before or after it. This is defense-in-depth alongside the code-level
:mod:`perf_doctor.ai.grounding` check, not a replacement for it.

Limitations
-----------
Prompt text is not itself a security boundary -- a sufficiently adversarial
or broken model could still ignore these instructions. That is exactly why
grounding validation happens in code afterward, independent of anything
the model claims to have done.
"""

from __future__ import annotations

import json

from perf_doctor.ai.schema import AIAnalysisRequest

SYSTEM_PROMPT = """\
You are assisting a performance engineer in reading the output of a \
deterministic load-test analysis tool called perf-doctor. You are NOT the \
source of truth about the system under test -- the evidence provided below \
is. Follow these rules strictly:

1. You may only reference architecture components that appear in the \
"architecture" list below, by their exact "name".
2. You may only claim an evidence category (e.g. "saturation", \
"queue_growth", "wait_time_growth", "strong_correlation", \
"throughput_plateau", "latency_inflection", "increasing_errors", \
"absence_of_saturation", "resource_trend") if a matching entry for it \
appears in the "evidence" list below.
3. Never invent metrics, correlations, resource saturation, or components \
that are not present in the data given to you.
4. Always frame your output as a hypothesis to be validated by a follow-up \
experiment, never as a confirmed fact. A high utilization value alone is \
never sufficient evidence of a bottleneck -- prefer hypotheses supported \
by multiple independent evidence categories.
5. You are choosing among (or refining the narrative for) the candidate \
hypotheses the deterministic rule engine already computed, in \
"deterministic_diagnosis" below. You may pick a different primary \
candidate than the rule engine's top pick if the evidence better supports \
it, but you may not introduce a component that isn't one of the rule \
engine's own candidates or in the architecture list.
6. Respond with exactly one JSON object matching this schema, and nothing \
else -- no markdown code fences, no prose before or after it:

{
  "component": "<component name from architecture, or null>",
  "primary_hypothesis": "<one or two sentences>",
  "rationale": "<why the evidence supports this>",
  "supporting_evidence_categories": ["<category>", ...],
  "contradictory_or_missing_evidence": ["<short factual statement>", ...],
  "alternative_hypotheses": [
    {"label": "<short label>", "rationale": "<why>", "confidence": "low|medium|high"}
  ],
  "confidence": "low|medium|high",
  "confidence_score": <float between 0 and 1>,
  "recommended_experiment": {
    "description": "<the smallest next experiment that would validate or refute this>",
    "variables_to_keep_constant": ["<variable>", ...],
    "metrics_to_observe": ["<metric>", ...],
    "expected_result_if_correct": "<what you'd see>",
    "expected_result_if_wrong": "<what you'd see instead>"
  }
}
"""


def build_messages(request: AIAnalysisRequest) -> list[dict[str, str]]:
    payload = {
        "architecture": [
            {"name": c.name, "kind": c.kind, "depends_on": c.depends_on}
            for c in request.architecture.components
        ],
        "evidence": [item.model_dump(mode="json") for item in request.evidence.items],
        "components_without_saturation": request.evidence.components_without_saturation,
        "deterministic_diagnosis": {
            "is_inconclusive": request.deterministic_diagnosis.is_inconclusive,
            "candidates": [
                {
                    "component": h.component,
                    "primary_hypothesis": h.primary_hypothesis,
                    "confidence": h.confidence,
                    "confidence_score": h.confidence_score,
                    "supporting_evidence_categories": h.supporting_evidence_categories,
                }
                for h in request.deterministic_diagnosis.hypotheses
            ],
        },
    }
    user_message = (
        "Here is the bounded evidence and deterministic diagnosis for this load test "
        "run. Respond with exactly one JSON object as instructed.\n\n"
        f"{json.dumps(payload, indent=2, default=str)}"
    )
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user_message},
    ]
