from __future__ import annotations

from perf_doctor.ingestion.loadtest.k6_json import K6JsonParser


def test_parses_k6_ndjson(fixtures_dir) -> None:
    parser = K6JsonParser(bucket_seconds=1)
    dataset = parser.parse(fixtures_dir / "k6" / "sample_results.json")

    assert dataset.source_format == "k6_json"
    assert len(dataset.throughput_rps) > 0
    assert "p50" in dataset.latency_ms
    assert dataset.active_users is not None


def test_tolerates_malformed_and_unknown_lines(fixtures_dir) -> None:
    # the fixture intentionally contains a malformed line and an unrelated
    # custom metric; parsing must not raise.
    parser = K6JsonParser(bucket_seconds=1)
    dataset = parser.parse(fixtures_dir / "k6" / "sample_results.json")
    assert dataset.throughput_rps.is_empty is False


def test_missing_file_raises(tmp_path) -> None:
    from perf_doctor.ingestion.loadtest.base import LoadTestParseError

    parser = K6JsonParser()
    import pytest

    with pytest.raises(LoadTestParseError):
        parser.parse(tmp_path / "does_not_exist.json")


def test_non_positive_bucket_seconds_rejected_at_construction() -> None:
    """bucket_seconds=0 used to crash deep inside pandas.resample with a
    cryptic ZeroDivisionError; it should fail fast and clearly instead."""
    import pytest

    with pytest.raises(ValueError, match="bucket_seconds"):
        K6JsonParser(bucket_seconds=0)

    with pytest.raises(ValueError, match="bucket_seconds"):
        K6JsonParser(bucket_seconds=-5)


def test_get_parser_passes_configured_bucket_seconds() -> None:
    from perf_doctor.ingestion.loadtest import get_parser

    parser = get_parser("k6_json", bucket_seconds=5)
    assert isinstance(parser, K6JsonParser)
    assert parser.bucket_seconds == 5
