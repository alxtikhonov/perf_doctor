from __future__ import annotations

from perf_doctor.analysis.engine import run_analysis
from perf_doctor.evidence.builder import build_evidence
from tests.unit.test_analysis_engine import _make_config, _make_dataset


def test_build_evidence_produces_expected_categories() -> None:
    dataset = _make_dataset()
    config = _make_config()
    analysis = run_analysis(dataset, config)
    bundle = build_evidence(analysis, config.architecture, dataset.start, dataset.end)

    categories = {item.category for item in bundle.items}
    assert "throughput_plateau" in categories
    assert "latency_inflection" in categories
    assert "saturation" in categories
    assert "strong_correlation" in categories

    saturation_items = bundle.items_by_category("saturation")
    assert all(item.component == "db_pool" for item in saturation_items)


def test_components_without_saturation_tracked() -> None:
    dataset = _make_dataset()
    config = _make_config()
    analysis = run_analysis(dataset, config)
    bundle = build_evidence(analysis, config.architecture, dataset.start, dataset.end)
    # db_pool IS saturated in this fixture, so it should not appear here
    assert "db_pool" not in bundle.components_without_saturation


def test_evidence_confidence_is_bounded() -> None:
    dataset = _make_dataset()
    config = _make_config()
    analysis = run_analysis(dataset, config)
    bundle = build_evidence(analysis, config.architecture, dataset.start, dataset.end)
    for item in bundle.items:
        assert 0.0 <= item.confidence <= 1.0
