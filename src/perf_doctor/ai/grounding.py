"""AI output grounding validation.

Responsibility
--------------
Reject an AI provider's structured output if it references anything not
actually present in the evidence bundle or architecture context it was
given. This is the concrete enforcement mechanism behind the project's
hard rule that AI must never invent metrics, topology, saturation,
correlations, or bottlenecks -- it is not merely a prompt instruction.

Input model
-----------
An :class:`~perf_doctor.ai.schema.AIHypothesisPayload` (already schema
-valid) plus the :class:`~perf_doctor.evidence.model.EvidenceBundle` and
:class:`~perf_doctor.config.models.ArchitectureContext` the request was
built from.

Output model
------------
``None`` on success. Raises
:class:`~perf_doctor.ai.errors.UngroundedAIOutputError` on the first
violation found, with a message specific enough to be fed back to the
model as a self-correction instruction (see
``perf_doctor.ai.openai_compatible``).

Algorithm
---------
1. **Component check**: if ``payload.component`` is set, it must be a
   component name declared in the architecture context. An AI cannot
   attribute a bottleneck to a component the user never told it about.
2. **Evidence category checks**: every category the AI claims as
   supporting evidence must correspond to something that is actually in
   the evidence bundle:
   - System-level categories (``throughput_plateau``, ``latency_inflection``,
     ``increasing_errors``) must simply be present somewhere in the bundle.
   - ``absence_of_saturation`` must correspond to at least one entry in
     ``evidence.components_without_saturation``.
   - Component-scoped categories (``saturation``, ``queue_growth``,
     ``wait_time_growth``, ``strong_correlation``, ``resource_trend``) must
     match an evidence item with that *exact* category *and*, if the AI
     named a component, that same component.

Limitations
-----------
This validates structured fields, not free text. A model could still write
a fabricated-sounding claim inside ``rationale`` prose without tripping
this check -- see the module docstring in ``perf_doctor.ai.prompt`` for how
the system prompt addresses that gap defense-in-depth style, since prose
fabrication cannot be fully eliminated by structural validation alone.
"""

from __future__ import annotations

from perf_doctor.ai.errors import UngroundedAIOutputError
from perf_doctor.ai.schema import AIHypothesisPayload
from perf_doctor.config.models import ArchitectureContext
from perf_doctor.evidence.model import EvidenceBundle

_SYSTEM_LEVEL_CATEGORIES = {"throughput_plateau", "latency_inflection", "increasing_errors"}
_COMPONENT_SCOPED_CATEGORIES = {
    "saturation",
    "queue_growth",
    "wait_time_growth",
    "strong_correlation",
    "resource_trend",
}


def validate_grounding(
    payload: AIHypothesisPayload,
    evidence: EvidenceBundle,
    architecture: ArchitectureContext,
) -> None:
    if payload.component is not None and payload.component not in architecture.component_names():
        raise UngroundedAIOutputError(
            f"Referenced component {payload.component!r} is not declared in the "
            "architecture context. Only components explicitly listed in the "
            "architecture may be named."
        )

    for category in payload.supporting_evidence_categories:
        if category in _SYSTEM_LEVEL_CATEGORIES:
            if not evidence.items_by_category(category):  # type: ignore[arg-type]
                raise UngroundedAIOutputError(
                    f"Claimed '{category}' evidence, but no such evidence exists in "
                    "the evidence bundle provided."
                )
        elif category == "absence_of_saturation":
            if not evidence.components_without_saturation:
                raise UngroundedAIOutputError(
                    "Claimed 'absence_of_saturation' evidence, but no component in "
                    "the evidence bundle showed absence of saturation."
                )
        elif category in _COMPONENT_SCOPED_CATEGORIES:
            matches = [
                item
                for item in evidence.items
                if item.category == category
                and (payload.component is None or item.component == payload.component)
            ]
            if not matches:
                raise UngroundedAIOutputError(
                    f"Claimed '{category}' evidence for component "
                    f"{payload.component!r}, but no matching evidence item exists in "
                    "the evidence bundle provided."
                )
        else:
            raise UngroundedAIOutputError(f"Unknown evidence category {category!r}.")
