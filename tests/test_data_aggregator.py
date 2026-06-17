"""Tests for InsightPulse data aggregator."""
import pytest
from datetime import datetime, timedelta
from insightpulse.config import Config, SourceConfig
from insightpulse.data_aggregator import aggregate, empty_metrics
from insightpulse.models import AggregatedData, TeamMetrics


def make_config(**overrides) -> Config:
    c = Config(
        linear=SourceConfig(enabled=False),
        github=SourceConfig(enabled=False),
        notion=SourceConfig(enabled=False),
        stripe=SourceConfig(enabled=False),
        slack=SourceConfig(enabled=False),
    )
    for k, v in overrides.items():
        setattr(c, k, v)
    return c


def test_empty_metrics_returns_zero_values():
    config = make_config()
    metrics = empty_metrics("test_source", config)

    assert metrics.source == "test_source"
    assert metrics.items_completed == 0
    assert metrics.items_in_progress == 0
    assert metrics.items_blocked == 0
    assert metrics.notable_items == []


def test_aggregate_skips_disabled_sources():
    config = make_config(
        linear=SourceConfig(enabled=False),
        github=SourceConfig(enabled=False),
    )
    result = aggregate(config)

    assert result.period_start is not None
    assert result.period_end is not None
    assert len(result.sources) == 0


def test_aggregated_data_to_dict():
    config = make_config()
    from insightpulse.data_aggregator import empty_metrics
    metrics = empty_metrics("linear", config)
    data = AggregatedData(
        period_start=config.period_start,
        period_end=config.period_end,
        sources={"linear": metrics},
    )
    d = data.to_dict()

    assert "linear" in d["sources"]
    assert d["sources"]["linear"]["items_completed"] == 0
    assert "period_start" in d
    assert "period_end" in d


def test_work_item_serialization():
    from insightpulse.models import WorkItem

    item = WorkItem(
        id="TEST-1",
        title="Fix authentication bug",
        source="linear",
        url="https://linear.app/test/ TEST-1",
        status="Done",
        completed_at=datetime(2026, 6, 1, 12, 0, 0),
        assignee="suhaas",
        labels=["bug", "auth"],
        extra={"due_date": "2026-06-05"},
    )

    assert item.id == "TEST-1"
    assert item.source == "linear"
    assert "auth" in item.labels


def test_week_range():
    from insightpulse.config import get_week_range
    start, end = get_week_range()

    # Start should be a Monday
    assert start.weekday() == 0  # Monday
    # End should be a Sunday
    assert end.weekday() == 6  # Sunday
    assert end > start
