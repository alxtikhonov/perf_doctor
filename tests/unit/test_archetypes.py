"""Unit tests for component archetype keyword matching. These are only
exercised indirectly via test_diagnosis_rules.py today; direct tests make
the keyword-matching contract explicit and catch regressions in isolation.
"""

from __future__ import annotations

from perf_doctor.diagnosis.archetypes import (
    CPU_SATURATION,
    DB_POOL,
    DOWNSTREAM_DEPENDENCY,
    GENERIC_ARCHETYPE,
    QUEUE_CONSUMER,
    archetype_for_kind,
)


def test_connection_pool_kinds_match_db_pool_archetype() -> None:
    for kind in ["connection_pool", "db_pool", "database_pool", "DB_POOL", "Connection_Pool"]:
        assert archetype_for_kind(kind) is DB_POOL


def test_application_kinds_match_cpu_archetype() -> None:
    for kind in ["application", "cpu", "compute", "CPU"]:
        assert archetype_for_kind(kind) is CPU_SATURATION


def test_queue_consumer_kinds_match_consumer_archetype() -> None:
    for kind in ["queue_consumer", "consumer", "kafka", "worker_pool", "Kafka"]:
        assert archetype_for_kind(kind) is QUEUE_CONSUMER


def test_downstream_kinds_match_dependency_archetype() -> None:
    for kind in ["downstream", "external_service", "dependency", "upstream_api", "third_party"]:
        assert archetype_for_kind(kind) is DOWNSTREAM_DEPENDENCY


def test_bare_pool_is_too_ambiguous_and_falls_back_to_generic() -> None:
    """ "pool" alone (thread pool? worker pool? connection pool?) is
    deliberately not a DB_POOL keyword -- see the worker_pool regression
    test above for why a bare generic word here would misfire."""
    assert archetype_for_kind("pool") is GENERIC_ARCHETYPE


def test_unknown_kind_falls_back_to_generic() -> None:
    for kind in ["cache", "load_balancer", "cdn", "message_broker"]:
        assert archetype_for_kind(kind) is GENERIC_ARCHETYPE


def test_first_matching_archetype_wins_on_ambiguous_kind() -> None:
    # Contains both "connection_pool" (DB_POOL) and "kafka" (QUEUE_CONSUMER)
    # keywords; DB_POOL is checked first in ARCHETYPES, so it should win.
    assert archetype_for_kind("connection_pool_kafka_sidecar") is DB_POOL


def test_worker_pool_matches_consumer_not_db_pool() -> None:
    """Regression test: "worker_pool" (a plausible real kind for a queue
    consumer's worker pool) must not match DB_POOL just because it
    contains the substring "pool" -- "pool" was removed from DB_POOL's
    keywords for exactly this reason."""
    assert archetype_for_kind("worker_pool") is QUEUE_CONSUMER


def test_external_service_matches_downstream_not_cpu() -> None:
    """Regression test: "external_service" must not match CPU_SATURATION
    just because it contains the substring "service" -- "service" was
    removed from CPU_SATURATION's keywords for exactly this reason."""
    assert archetype_for_kind("external_service") is DOWNSTREAM_DEPENDENCY


def test_every_archetype_template_formats_without_error() -> None:
    archetypes = (DB_POOL, CPU_SATURATION, QUEUE_CONSUMER, DOWNSTREAM_DEPENDENCY, GENERIC_ARCHETYPE)
    for archetype in archetypes:
        formatted = archetype.hypothesis_template.format(component="my_component")
        assert "my_component" in formatted
        for metric_template in archetype.metrics_to_observe_template:
            metric_template.format(component="my_component")  # should not raise
