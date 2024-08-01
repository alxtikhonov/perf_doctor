from __future__ import annotations

from datetime import datetime, timezone

import httpx
import pytest

from perf_doctor.ingestion.metrics.base import MetricsCollectorError
from perf_doctor.ingestion.metrics.prometheus import PrometheusCollector


def _client_with_handler(handler) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_single_series_query() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "status": "success",
                "data": {
                    "resultType": "matrix",
                    "result": [
                        {"metric": {}, "values": [[1704067200, "1.5"], [1704067215, "2.5"]]}
                    ],
                },
            },
        )

    collector = PrometheusCollector(
        base_url="http://prom.local", client=_client_with_handler(handler)
    )
    dataset = collector.collect(
        {"cpu": "avg(cpu)"},
        datetime(2024, 1, 1, tzinfo=timezone.utc),
        datetime(2024, 1, 1, 1, tzinfo=timezone.utc),
    )
    series = dataset["cpu"].to_pandas()
    assert list(series.values) == [1.5, 2.5]
    assert series.index[0] == datetime(2024, 1, 1, tzinfo=timezone.utc)


def test_multi_series_merged_by_sum() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "status": "success",
                "data": {
                    "resultType": "matrix",
                    "result": [
                        {"metric": {"instance": "a"}, "values": [[1704067200, "1.0"]]},
                        {"metric": {"instance": "b"}, "values": [[1704067200, "2.0"]]},
                    ],
                },
            },
        )

    collector = PrometheusCollector(
        base_url="http://prom.local", client=_client_with_handler(handler)
    )
    dataset = collector.collect(
        {"connections": "connections_active"},
        datetime(2024, 1, 1, tzinfo=timezone.utc),
        datetime(2024, 1, 1, 1, tzinfo=timezone.utc),
    )
    series = dataset["connections"].to_pandas()
    assert series.iloc[0] == 3.0


def test_empty_result_returns_empty_series() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, json={"status": "success", "data": {"resultType": "matrix", "result": []}}
        )

    collector = PrometheusCollector(
        base_url="http://prom.local", client=_client_with_handler(handler)
    )
    dataset = collector.collect(
        {"missing": "nonexistent_metric"},
        datetime(2024, 1, 1, tzinfo=timezone.utc),
        datetime(2024, 1, 1, 1, tzinfo=timezone.utc),
    )
    assert dataset["missing"].is_empty


def test_http_error_raises_collector_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, json={"status": "error", "error": "boom"})

    collector = PrometheusCollector(
        base_url="http://prom.local", client=_client_with_handler(handler)
    )
    with pytest.raises(MetricsCollectorError):
        collector.collect(
            {"cpu": "avg(cpu)"},
            datetime(2024, 1, 1, tzinfo=timezone.utc),
            datetime(2024, 1, 1, 1, tzinfo=timezone.utc),
        )
