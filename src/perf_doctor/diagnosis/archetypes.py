"""Component archetype templates.

Responsibility
--------------
Map an architecture component's declared ``kind`` (free text, e.g.
``"connection_pool"``, ``"queue_consumer"``) to the human-readable framing
of a hypothesis about that component: how to phrase the primary claim, what
experiment would validate it, which variables to hold constant, and what
"correct" vs "wrong" looks like.

Design rationale
-----------------
Rather than hard-coding "if component is a DB pool do X", the diagnosis
engine matches ``kind`` against a small set of keyword-based archetypes.
This keeps the four required scenarios (connection pool, CPU/application,
queue consumer, downstream dependency) well-served out of the box while
staying extensible: a project can declare a component of a kind that
matches none of the built-in archetypes and still get a reasonable,
if more generic, hypothesis via ``GENERIC_ARCHETYPE``.

Limitations
-----------
Keyword matching on ``kind`` is intentionally simple and case-insensitive
substring matching -- it will not disambiguate a component whose ``kind``
happens to contain more than one archetype's keywords beyond "first match
wins" order in :data:`ARCHETYPES`.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ComponentArchetype:
    name: str
    kind_keywords: tuple[str, ...]
    hypothesis_template: str
    rationale_template: str
    experiment_description_template: str
    variables_to_keep_constant: tuple[str, ...]
    metrics_to_observe_template: tuple[str, ...]
    expected_if_correct: str
    expected_if_wrong: str


DB_POOL = ComponentArchetype(
    name="connection_pool_exhaustion",
    kind_keywords=("connection_pool", "db_pool", "pool", "database_pool"),
    hypothesis_template=(
        "The '{component}' connection pool is exhausted under load, and requests are "
        "queuing for a connection rather than being processed -- this, not raw compute "
        "capacity, is limiting throughput."
    ),
    rationale_template=(
        "Requests waiting for a pooled connection add directly to end-to-end latency "
        "without consuming CPU, which produces exactly this pattern: throughput plateaus, "
        "latency inflects, and the pool's utilization/wait-time metrics move together with "
        "user-facing latency."
    ),
    experiment_description_template=(
        "Increase the '{component}' pool's max size by a fixed increment (e.g. +50%) with "
        "everything else unchanged, and re-run the same load profile."
    ),
    variables_to_keep_constant=(
        "load profile and target throughput/concurrency",
        "application code and query patterns",
        "downstream database instance size/class",
        "test duration and environment",
    ),
    metrics_to_observe_template=(
        "{component}_active_connections or equivalent pool utilization",
        "{component} wait time / queue depth for a connection",
        "latency p95/p99",
        "throughput_rps",
        "database-side CPU/IOPS (to rule out the DB itself)",
    ),
    expected_if_correct=(
        "Throughput scales past the previous plateau and latency inflection shifts to a "
        "higher load level, tracking the new, larger pool size."
    ),
    expected_if_wrong=(
        "Throughput plateaus at approximately the same point despite the larger pool, "
        "pointing at a different limiting resource (e.g. CPU or the database itself)."
    ),
)

CPU_SATURATION = ComponentArchetype(
    name="cpu_saturation",
    kind_keywords=("application", "cpu", "service", "compute"),
    hypothesis_template=(
        "The '{component}' service is CPU-bound under load: available compute capacity, "
        "not an external dependency, is limiting throughput."
    ),
    rationale_template=(
        "Sustained CPU saturation coinciding with a throughput plateau and latency "
        "inflection, without saturation evidence on pools or downstream dependencies, is "
        "the signature of a compute-bound service rather than an I/O-bound one."
    ),
    experiment_description_template=(
        "Scale '{component}' horizontally (add one additional instance/replica) or "
        "vertically (more CPU per instance) with the same load profile, and compare."
    ),
    variables_to_keep_constant=(
        "load profile and target throughput/concurrency",
        "application code and configuration",
        "downstream dependency capacity",
        "test duration and environment",
    ),
    metrics_to_observe_template=(
        "{component} CPU utilization",
        "throughput_rps",
        "latency p95/p99",
        "GC pause time / event-loop lag if applicable",
    ),
    expected_if_correct=(
        "Additional compute capacity raises the throughput ceiling roughly in proportion "
        "to the added capacity, and the previous plateau/inflection point shifts higher."
    ),
    expected_if_wrong=(
        "Throughput plateaus at approximately the same point despite additional compute, "
        "pointing at a non-CPU bottleneck (pool, downstream dependency, or the load "
        "generator itself)."
    ),
)

QUEUE_CONSUMER = ComponentArchetype(
    name="consumer_saturation",
    kind_keywords=("queue_consumer", "consumer", "kafka", "worker_pool"),
    hypothesis_template=(
        "The '{component}' consumer group cannot keep up with the incoming message rate; "
        "growing consumer lag, not producer-side or API-layer capacity, is the limiting "
        "factor for end-to-end throughput."
    ),
    rationale_template=(
        "A consistently growing lag/backlog alongside a throughput plateau, with the "
        "producer/API layer showing no saturation of its own, indicates the bottleneck is "
        "downstream of ingestion, in message processing capacity."
    ),
    experiment_description_template=(
        "Increase '{component}' consumer parallelism (partitions and/or consumer instances) "
        "by a fixed increment with the same load profile, and compare lag growth."
    ),
    variables_to_keep_constant=(
        "producer/load profile and message size distribution",
        "topic partition count is changed deliberately and documented, not left implicit",
        "processing logic per message",
        "test duration and environment",
    ),
    metrics_to_observe_template=(
        "{component} consumer lag / backlog depth",
        "consumer group CPU and fetch rate",
        "throughput_rps",
        "end-to-end processing latency",
    ),
    expected_if_correct=(
        "Consumer lag stabilizes or grows more slowly at the same offered load, and "
        "end-to-end throughput rises correspondingly."
    ),
    expected_if_wrong=(
        "Lag continues to grow at a similar rate despite added consumer parallelism, "
        "pointing at a downstream constraint (e.g. a shared database the consumers write "
        "to) rather than consumer count itself."
    ),
)

DOWNSTREAM_DEPENDENCY = ComponentArchetype(
    name="slow_downstream_dependency",
    kind_keywords=("downstream", "external_service", "dependency", "upstream_api", "third_party"),
    hypothesis_template=(
        "Calls to the downstream dependency '{component}' are slow under load, and the "
        "primary service is blocked waiting on them rather than being limited by its own "
        "compute or connection pool capacity."
    ),
    rationale_template=(
        "Growing wait time on the call to '{component}', strongly correlated with overall "
        "latency, combined with the primary service showing no CPU or pool saturation of "
        "its own, points at an external dependency as the limiting factor."
    ),
    experiment_description_template=(
        "Reproduce the same load profile against a stubbed/mocked '{component}' with fixed, "
        "low latency, holding everything else constant, and compare throughput/latency."
    ),
    variables_to_keep_constant=(
        "load profile and target throughput/concurrency",
        "primary service code, configuration and instance sizing",
        "network path/region between the primary service and the test environment",
        "test duration and environment",
    ),
    metrics_to_observe_template=(
        "{component} call wait time / latency",
        "throughput_rps",
        "latency p95/p99 of the primary service",
        "primary service CPU and connection pool utilization (to confirm they stay healthy)",
    ),
    expected_if_correct=(
        "With '{component}' stubbed to low, fixed latency, throughput rises substantially "
        "and the previous latency inflection disappears or shifts far higher."
    ),
    expected_if_wrong=(
        "Throughput and latency remain similar even with '{component}' stubbed out, "
        "pointing at a bottleneck internal to the primary service instead."
    ),
)

GENERIC_ARCHETYPE = ComponentArchetype(
    name="generic_component_bottleneck",
    kind_keywords=(),
    hypothesis_template=(
        "The '{component}' component shows saturation-linked evidence of being a scaling "
        "bottleneck for this workload."
    ),
    rationale_template=(
        "Multiple independent signals -- resource saturation and/or growing queueing on "
        "'{component}', alongside a system-level throughput plateau and latency inflection "
        "-- converge on this component."
    ),
    experiment_description_template=(
        "Increase '{component}''s capacity by a fixed, documented increment with the same "
        "load profile, and compare against this baseline run."
    ),
    variables_to_keep_constant=(
        "load profile and target throughput/concurrency",
        "everything except '{component}''s capacity",
        "test duration and environment",
    ),
    metrics_to_observe_template=(
        "{component} utilization/saturation metrics",
        "throughput_rps",
        "latency p95/p99",
    ),
    expected_if_correct="Throughput rises and the previous plateau/inflection point shifts higher.",
    expected_if_wrong="The plateau/inflection point stays roughly the same, pointing elsewhere.",
)

ARCHETYPES: tuple[ComponentArchetype, ...] = (
    DB_POOL,
    CPU_SATURATION,
    QUEUE_CONSUMER,
    DOWNSTREAM_DEPENDENCY,
)


def archetype_for_kind(kind: str) -> ComponentArchetype:
    lowered = kind.lower()
    for archetype in ARCHETYPES:
        if any(keyword in lowered for keyword in archetype.kind_keywords):
            return archetype
    return GENERIC_ARCHETYPE
