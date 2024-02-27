from __future__ import annotations

from perf_doctor.ingestion.loadtest.locust_csv import LocustCsvParser


def test_parses_aggregated_rows_only(fixtures_dir) -> None:
    parser = LocustCsvParser()
    dataset = parser.parse(fixtures_dir / "locust" / "sample_stats_history.csv")

    assert dataset.source_format == "locust_csv"
    assert len(dataset.throughput_rps) == 10
    assert set(dataset.latency_ms.keys()) == {"p50", "p90", "p95", "p99"}
    assert dataset.active_users is not None
    assert len(dataset.active_users) == 10


def test_throughput_increases_with_load(fixtures_dir) -> None:
    parser = LocustCsvParser()
    dataset = parser.parse(fixtures_dir / "locust" / "sample_stats_history.csv")
    values = [p.value for p in dataset.throughput_rps.points]
    assert values == sorted(values)
    assert values[0] < values[-1]


def test_error_rate_computed_safely(fixtures_dir) -> None:
    parser = LocustCsvParser()
    dataset = parser.parse(fixtures_dir / "locust" / "sample_stats_history.csv")
    values = [p.value for p in dataset.error_rate.points]
    assert all(v >= 0 for v in values)
    assert values[-1] > 0
