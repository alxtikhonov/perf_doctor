"""Evidence data model.

Responsibility
--------------
Define the structured, bounded representation of "what was actually
observed" that sits between the deterministic analysis engine and the
diagnosis layer (rule-based and, optionally, AI). Every field here is meant
to be small, factual, and traceable back to a specific detector run --
there is no interpretation or hypothesis-forming at this layer.

Categories
----------
Evidence items are tagged with one of a fixed set of categories, matching
the independent signal types the diagnosis rules look for:
``throughput_plateau``, ``latency_inflection``, ``saturation``,
``queue_growth``, ``wait_time_growth``, ``strong_correlation``,
``increasing_errors``, ``absence_of_saturation``, and the catch-all
``resource_trend`` for monotonic trends that don't fit the queue/wait-time
naming heuristics.

Why "absence_of_saturation" is a first-class category
-------------------------------------------------------
A hypothesis that "component X is the bottleneck" is more credible when
components that *could* plausibly be the bottleneck instead are
demonstrably *not* saturated. Treating absence-of-saturation as its own
evidence item (rather than just "no evidence") lets the rule engine count
it as one of the independent signals required to promote a hypothesis.

Limitations
-----------
Evidence items carry a small ``detail`` dict of numeric facts (ratios,
slopes, p-values) -- deliberately not the underlying series. This bundle,
not the normalized dataset, is what an AI provider is allowed to see.
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

EvidenceCategory = Literal[
    "throughput_plateau",
    "latency_inflection",
    "saturation",
    "queue_growth",
    "wait_time_growth",
    "strong_correlation",
    "increasing_errors",
    "absence_of_saturation",
    "resource_trend",
]


class EvidenceItem(BaseModel):
    category: EvidenceCategory
    component: str | None = None
    metric: str | None = None
    description: str
    confidence: float = Field(ge=0.0, le=1.0)
    detail: dict[str, float | str | None] = Field(default_factory=dict)


class EvidenceBundle(BaseModel):
    generated_at: datetime
    load_level_source: str
    window_start: datetime
    window_end: datetime
    items: list[EvidenceItem] = Field(default_factory=list)
    components_without_saturation: list[str] = Field(default_factory=list)

    def items_by_category(self, category: EvidenceCategory) -> list[EvidenceItem]:
        return [i for i in self.items if i.category == category]

    def items_for_component(self, component: str) -> list[EvidenceItem]:
        return [i for i in self.items if i.component == component]

    def components_with_evidence(self) -> list[str]:
        seen: list[str] = []
        for item in self.items:
            if item.component and item.component not in seen:
                seen.append(item.component)
        return seen

    def categories_for_component(self, component: str) -> set[EvidenceCategory]:
        return {i.category for i in self.items_for_component(component)}
