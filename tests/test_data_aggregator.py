"""Tests for InsightPulse data aggregator — pre-existing tests + per-source fetchers."""

from __future__ import annotations

from datetime import UTC, datetime
from unittest.mock import MagicMock, patch

import pytest
import requests

from insightpulse.config import Config, SourceConfig
from insightpulse.data_aggregator import (
    _is_sensitive_title,
    aggregate,
    empty_metrics,
    fetch_github,
    fetch_linear,
    fetch_notion,
    fetch_stripe,
)
from insightpulse.models import AggregatedData, WorkItem

# ============================================================
# Fixtures / helpers
# ============================================================


# Fixed period matching the hardcoded dates in the fixtures below (Mon 2026-06-22
# through Sun 2026-06-28). Config() defaults to the *real* current week, which made
# every date-filtered fetcher test fail once that week passed. Pin it instead.
FIXTURE_PERIOD_START = datetime(2026, 6, 22, 0, 0, 0, tzinfo=UTC)
FIXTURE_PERIOD_END = datetime(2026, 6, 28, 23, 59, 59, tzinfo=UTC)


def _lookback_days_covering(moment: datetime) -> int:
    """Days of lookback needed so a now()-anchored window still includes ``moment``."""
    return max(14, (datetime.now(UTC) - moment).days + 7)


def make_config(**overrides) -> Config:
    c = Config(
        linear=SourceConfig(enabled=False),
        github=SourceConfig(enabled=False),
        notion=SourceConfig(enabled=False),
        stripe=SourceConfig(enabled=False),
        slack=SourceConfig(enabled=False),
        period_start=FIXTURE_PERIOD_START,
        period_end=FIXTURE_PERIOD_END,
    )
    for k, v in overrides.items():
        setattr(c, k, v)
    return c


def _resp(status=200, json_data=None, text=""):
    r = MagicMock(spec=requests.Response)
    r.status_code = status
    r.ok = 200 <= status < 400
    r.text = text or ""
    if json_data is not None:
        r.json.return_value = json_data
    else:
        r.json.side_effect = ValueError("no json")
    return r


# ============================================================
# Pre-existing tests
# ============================================================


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
    assert start.weekday() == 0
    assert end.weekday() == 6
    assert end > start


# ============================================================
# New tests: per-source fetchers
# ============================================================


def test_fetch_linear_parses_issues():
    config = make_config(
        linear=SourceConfig(enabled=True, api_key="lin_api_test", extra={"team_id": "TEAM-1"}),
    )
    # Two GraphQL calls: completed + in-progress. Return different responses.
    completed_resp = _resp(
        200,
        {
            "data": {
                "issues": {
                    "nodes": [
                        {
                            "id": "issue-1",
                            "identifier": "ENG-1",
                            "title": "Fix bug",
                            "url": "https://linear.app/issue-1",
                            "state": {"name": "Done"},
                            "assignee": {"name": "alice", "email": "[email protected]"},
                            "completedAt": "2026-06-23T10:00:00Z",
                            "labels": {"nodes": [{"name": "bug"}]},
                            "dueDate": "2026-06-25",
                        }
                    ]
                }
            }
        },
    )
    in_progress_resp = _resp(200, {"data": {"issues": {"nodes": []}}})

    with patch(
        "insightpulse.data_aggregator.requests.post", side_effect=[completed_resp, in_progress_resp]
    ) as mock_post:
        metrics = fetch_linear(config)

    assert metrics.source == "linear"
    assert metrics.items_completed == 1
    assert len(metrics.notable_items) == 1
    assert metrics.notable_items[0].title == "Fix bug"
    assert metrics.notable_items[0].assignee == "alice"
    # Two calls: one for completed, one for in-progress
    assert mock_post.call_count == 2


def test_fetch_github_collects_prs_by_repo():
    config = make_config(
        github=SourceConfig(
            enabled=True,
            api_key="ghp_test",
            extra={"repos": ["owner/repo1"], "org": "owner"},
        ),
    )
    prs_resp = _resp(
        200,
        [
            {
                "number": 42,
                "title": "Add new feature",
                "html_url": "https://github.com/owner/repo1/pull/42",
                "merged_at": "2026-06-23T10:00:00Z",
                "user": {"login": "alice"},
                "labels": [{"name": "enhancement"}],
            }
        ],
    )

    with patch("insightpulse.data_aggregator.requests.get", return_value=prs_resp) as mock_get:
        metrics = fetch_github(config)

    assert metrics.source == "github"
    assert metrics.items_completed == 1
    assert len(metrics.notable_items) == 1
    assert metrics.notable_items[0].title == "Add new feature"
    assert metrics.notable_items[0].assignee == "alice"
    called_url = mock_get.call_args.args[0]
    assert "repos/owner/repo1/pulls" in called_url


def test_fetch_github_search_org_falls_back():
    """When no repos are configured but an org is, use /search/issues."""
    config = make_config(
        github=SourceConfig(
            enabled=True,
            api_key="ghp_test",
            extra={"repos": [], "org": "myorg"},
        ),
    )
    search_resp = _resp(
        200,
        {
            "items": [
                {
                    "number": 99,
                    "title": "Searched PR",
                    "html_url": "https://github.com/myorg/repo/pull/99",
                    "closed_at": "2026-06-23T10:00:00Z",
                    "user": {"login": "bob"},
                    "labels": [],
                }
            ]
        },
    )

    with patch("insightpulse.data_aggregator.requests.get", return_value=search_resp) as mock_get:
        metrics = fetch_github(config)

    assert metrics.items_completed == 1
    assert metrics.notable_items[0].title == "Searched PR"
    called_url = mock_get.call_args.args[0]
    assert "search/issues" in called_url
    # Query string contains the org filter
    params = mock_get.call_args.kwargs["params"]
    assert "org:myorg" in params["q"]


def test_fetch_stripe_sums_mrr(monkeypatch):
    config = make_config(stripe=SourceConfig(enabled=True, api_key="sk_test_xxx"))

    # Build the mock objects with simple attribute access — the real Stripe
    # SDK uses `sub.items.data[0].price.unit_amount` and
    # `sub.items.data[0].quantity`, so we mirror that shape.
    class FakePrice:
        def __init__(self, unit_amount):
            self.unit_amount = unit_amount

    class FakeLineItem:
        def __init__(self, unit_amount, quantity):
            self.price = FakePrice(unit_amount)
            self.quantity = quantity

    class FakeSub:
        def __init__(self, unit_amount, quantity, created):
            self.items = type("Items", (), {"data": [FakeLineItem(unit_amount, quantity)]})()
            self.created = created

    subs = [FakeSub(4900, 1, 1719120000), FakeSub(9900, 1, 1719120000)]

    class FakeSubscriptionAPI:
        @staticmethod
        def list(**kwargs):
            class _Paged:
                def auto_paging_iter(self_inner):
                    return iter(subs)

            return _Paged()

    class FakeStripe:
        api_key = None
        Subscription = FakeSubscriptionAPI

    sys_modules = __import__("sys").modules
    sys_modules["stripe"] = FakeStripe

    metrics = fetch_stripe(config)
    assert metrics.source == "stripe"
    assert "MRR: $148" in metrics.summary


def test_fetch_slack_separates_wins_from_blockers():
    """Scan Slack for #wins and #blockers; verify the wins/blockers split."""
    from insightpulse.data_aggregator import fetch_slack as fetch_slack_fn

    config = make_config(
        slack=SourceConfig(
            enabled=True,
            api_key="xoxb-test",
            extra={"channels": ["wins", "blockers"]},
        ),
    )

    # Build timestamps inside the current week (Mon-Sun) so the date filter
    # in fetch_slack includes them. The aggregator uses config.period_start
    # which is the Monday of the current week.
    period_mid = config.period_start + (config.period_end - config.period_start) / 2
    ts_wins_1 = str(period_mid.timestamp())
    ts_wins_2 = str(period_mid.timestamp() + 1)
    ts_block_1 = str(period_mid.timestamp() + 2)

    list_resp = _resp(
        200,
        {
            "channels": [
                {"id": "C-WINS", "name": "wins"},
                {"id": "C-BLOCK", "name": "blockers"},
            ]
        },
    )

    history_responses = [
        _resp(
            200,
            {
                "messages": [
                    {"ts": ts_wins_1, "text": "Shipped the new dashboard"},
                    {"ts": ts_wins_2, "text": "Closed 5 PRs"},
                ]
            },
        ),
        _resp(
            200,
            {
                "messages": [
                    {"ts": ts_block_1, "text": "Auth refactor is blocked on infra review"},
                ]
            },
        ),
    ]

    with patch(
        "insightpulse.data_aggregator.requests.get",
        side_effect=[
            list_resp,
            history_responses[0],
            list_resp,
            history_responses[1],
        ],
    ):
        metrics = fetch_slack_fn(config)

    assert metrics.source == "slack"
    assert metrics.items_completed == 2  # 2 wins
    assert metrics.items_blocked == 1  # 1 blocker
    wins = [i for i in metrics.notable_items if i.status == "wins"]
    blocks = [i for i in metrics.notable_items if i.status == "blockers"]
    assert len(wins) == 2
    assert len(blocks) == 1
    assert "blocked" in blocks[0].title.lower()


# ============================================================
# New tests: sensitive-title filter (log redaction)
# ============================================================


def test_fetch_notion_log_does_not_contain_full_secret_title(caplog):
    """When a sensitive page is filtered, the log line must not contain the full secret."""
    import logging

    config = make_config(
        notion=SourceConfig(enabled=True, api_key="secret_test"),
    )
    # fetch_notion uses a rolling lookback anchored to datetime.now(), not the
    # config period, so the window must be wide enough to still include the
    # fixture's hardcoded last_edited_time as real time moves on.
    config.notion.extra["lookback_days"] = _lookback_days_covering(FIXTURE_PERIOD_START)

    # Notion search returns 2 pages: one sensitive, one safe.
    secret_title = (
        "Maton Api Key = 7TMcK6bxowbWNmFOt6rfi0dD46kbWnfr8EEg1sM3fLs5zR5PoiBC9h0wDnXKqjLL"
    )
    search_resp = _resp(
        200,
        {
            "results": [
                {
                    "id": "p-1",
                    "last_edited_time": "2026-06-24T00:00:00Z",
                    "url": "https://app.notion.com/p-1",
                    "properties": {
                        "title": {
                            "type": "title",
                            "title": [{"plain_text": secret_title}],
                        }
                    },
                },
                {
                    "id": "p-2",
                    "last_edited_time": "2026-06-24T00:00:00Z",
                    "url": "https://app.notion.com/p-2",
                    "properties": {
                        "title": {
                            "type": "title",
                            "title": [{"plain_text": "Shipped the rewrite"}],
                        }
                    },
                },
            ]
        },
    )

    with (
        caplog.at_level(logging.INFO, logger="insightpulse.data_aggregator"),
        patch("insightpulse.data_aggregator.requests.post", return_value=search_resp),
    ):
        metrics = fetch_notion(config)

    # The sensitive page was filtered, the safe one included
    assert len(metrics.notable_items) == 1
    assert metrics.notable_items[0].title == "Shipped the rewrite"
    assert metrics.summary.endswith("1 sensitive page(s) filtered")

    # The log message must not contain the full secret
    log_text = caplog.text
    assert secret_title not in log_text
    # The redaction is visible (placeholder or truncated form)
    assert "[REDACTED]" in log_text or "Maton A…" in log_text or "Maton …" in log_text


# ============================================================
# New tests: _is_sensitive_title
# ============================================================


@pytest.mark.parametrize(
    "title",
    [
        "Maton Api Key = 7TMcK6bxowbWNmFOt6rfi0dD46kbWnfr8EEg1sM3fLs5zR5PoiBC9h0wDnXKqjLL",
        "SSH Key Backup",
        "Stripe credentials",
        "Production connection string",
        "Endpoint URL for prod",
        "Webhook URL for prod",
        "Recovery code: 12345",
        "API key for Resend",
    ],
)
def test_is_sensitive_title_catches_obvious_secrets(title):
    assert _is_sensitive_title(title) is True


@pytest.mark.parametrize(
    "title",
    [
        "Shipped the rewrite",
        "Q2 retrospective notes",
        "Team retreat planning notes",
        "Week of June 18, 2026",
        "Pricing keyword research",
        "https://app.notion.com/p/389dfb08b109819084e8ec5c11d736a7",
    ],
)
def test_is_sensitive_title_passes_clean_titles(title):
    assert _is_sensitive_title(title) is False
