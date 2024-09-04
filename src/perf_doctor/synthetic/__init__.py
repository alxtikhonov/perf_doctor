"""Deterministic synthetic performance datasets.

Responsibility
--------------
Generate reproducible, seeded workload + metrics datasets that exhibit the
signature of a specific, well-understood bottleneck pattern, without
requiring a real load test or a real Prometheus server. These exist for
three reasons: they let a new user try the whole pipeline in seconds
(``perf-doctor demo <scenario>``), they document what each bottleneck
"looks like" in data, and -- most importantly -- they are the fixtures the
automated test suite uses to prove the deterministic analysis engine
correctly identifies each pattern without any AI involved.

Every generator here is a pure function of its ``seed`` argument: the same
seed always produces byte-identical output.
"""

from perf_doctor.synthetic.generators import (
    SCENARIOS,
    SyntheticScenario,
    generate_cpu_saturation,
    generate_db_pool_exhaustion,
    generate_inconclusive,
    generate_kafka_consumer_saturation,
    generate_slow_downstream_dependency,
)

__all__ = [
    "SCENARIOS",
    "SyntheticScenario",
    "generate_cpu_saturation",
    "generate_db_pool_exhaustion",
    "generate_inconclusive",
    "generate_kafka_consumer_saturation",
    "generate_slow_downstream_dependency",
]
