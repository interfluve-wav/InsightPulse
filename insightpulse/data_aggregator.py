"""
InsightPulse — Data Aggregator

Pulls from: Linear, GitHub, Notion, Stripe (all optional).
Each source has its own function; the main run() function calls all enabled sources.
"""
from __future__ import annotations

import json
import logging
import os
import re
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Optional

import requests

from insightpulse.config import Config, load_config
from insightpulse.models import AggregatedData, TeamMetrics, WorkItem

logger = logging.getLogger(__name__)


# ============================================================
# Helpers
# ============================================================

def _github_headers(token: Optional[str]) -> dict:
    headers = {"Accept": "application/vnd.github.v3+json"}
    if token:
        headers["Authorization"] = f"token {token}"
    return headers


def _parse_date(val: Any) -> Optional[datetime]:
    """Parse an ISO date string or return None."""
    if val is None:
        return None
    if isinstance(val, datetime):
        return val
    try:
        return datetime.fromisoformat(str(val).replace("Z", "+00:00"))
    except Exception:
        return None


def _in_range(item_dt: Optional[datetime], start: datetime, end: datetime) -> bool:
    if item_dt is None:
        return False
    return start <= item_dt.replace(tzinfo=None) <= end.replace(tzinfo=None)


# ============================================================
# Source: Linear
# ============================================================

def fetch_linear(config: Config) -> TeamMetrics:
    """Fetch completed Linear issues for the configured period."""
    api_key = config.linear.api_key
    if not api_key:
        return empty_metrics("linear", config)

    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
    base = "https://api.linear.app/graphql"

    query = """
    query WeekIssues($teamId: String!, $updatedAfter: DateTime!) {
      issues(
        filter: {
          team: { id: { eq: $teamId } }
          completedAt: { gte: $updatedAfter }
          state: { name: { ne: "Triage" } }
        }
        first: 50
      ) {
        nodes {
          id
          identifier
          title
          url
          state { name }
          assignee { name email }
          completedAt
          labels { nodes { name } }
          dueDate
        }
      }
    }
    """
    # Linear team ID is typically the slug in the URL, e.g. "TEAM-abc"
    team_id = os.getenv("LINEAR_TEAM_ID", "")
    variables = {
        "teamId": team_id,
        "updatedAfter": config.period_start.isoformat(),
    }

    try:
        resp = requests.post(
            base,
            headers=headers,
            json={"query": query, "variables": variables},
            timeout=15,
        )
        resp.raise_for_status()
        data = resp.json()
        raw_nodes = data.get("data", {}).get("issues", {}).get("nodes", [])

        completed_items = []
        in_progress_items = []

        for node in raw_nodes:
            completed_at = _parse_date(node.get("completedAt"))
            if not _in_range(completed_at, config.period_start, config.period_end):
                continue

            item = WorkItem(
                id=node.get("identifier", node.get("id", "")),
                title=node.get("title", ""),
                source="linear",
                url=node.get("url", ""),
                status=node.get("state", {}).get("name", "Unknown"),
                completed_at=completed_at,
                assignee=node.get("assignee", {}).get("name") if node.get("assignee") else None,
                labels=[lbl.get("name", "") for lbl in node.get("labels", {}).get("nodes", [])],
                extra={"due_date": node.get("dueDate")},
            )
            completed_items.append(item)

        # Fetch in-progress (started, not completed)
        in_progress_query = """
        query WeekInProgress($teamId: String!, $updatedAfter: DateTime!) {
          issues(
            filter: {
              team: { id: { eq: $teamId } }
              startedAt: { gte: $updatedAfter }
              completedAt: { eq: null }
            }
            first: 20
          ) {
            nodes {
              id
              identifier
              title
              url
              state { name }
              assignee { name }
              startedAt
              labels { nodes { name } }
            }
          }
        }
        """
        resp2 = requests.post(
            base,
            headers=headers,
            json={"query": in_progress_query, "variables": variables},
            timeout=15,
        )
        if resp2.ok:
            for node in resp2.json().get("data", {}).get("issues", {}).get("nodes", []):
                in_progress_items.append(
                    WorkItem(
                        id=node.get("identifier", node.get("id", "")),
                        title=node.get("title", ""),
                        source="linear",
                        url=node.get("url", ""),
                        status=node.get("state", {}).get("name", "In Progress"),
                        assignee=node.get("assignee", {}).get("name"),
                        labels=[lbl.get("name", "") for lbl in node.get("labels", {}).get("nodes", [])],
                    )
                )

        blocked = [i for i in in_progress_items if "blocked" in " ".join(i.labels).lower()]

        return TeamMetrics(
            source="linear",
            period_start=config.period_start,
            period_end=config.period_end,
            items_completed=len(completed_items),
            items_in_progress=len(in_progress_items),
            items_blocked=len(blocked),
            notable_items=completed_items[:10],  # top 10 most recent
        )
    except Exception as exc:
        logger.warning("[Linear] Fetch failed: %s", exc)
        return empty_metrics("linear", config)


# ============================================================
# Source: GitHub
# ============================================================

def fetch_github(config: Config) -> TeamMetrics:
    """Fetch merged PRs from GitHub for the configured period."""
    token = config.github.api_key
    headers = _github_headers(token)

    repos_raw = os.getenv("GITHUB_REPOS", "")
    repos = [r.strip() for r in repos_raw.split(",") if r.strip()] if repos_raw else []

    # e.g. "owner/repo" — if GITHUB_TOKEN is set we fetch org repos; else personal
    org = os.getenv("GITHUB_ORG", "")

    all_prs: list[WorkItem] = []
    base_url = "https://api.github.com"

    try:
        # If repos are specified, use them directly
        if repos:
            for repo in repos:
                url = f"{base_url}/repos/{repo}/pulls"
                params = {"state": "closed", "sort": "updated", "per_page": 30}
                resp = requests.get(url, headers=headers, params=params, timeout=15)
                if not resp.ok:
                    continue
                for pr in resp.json():
                    merged_at = _parse_date(pr.get("merged_at"))
                    if not merged_at or not _in_range(merged_at, config.period_start, config.period_end):
                        continue
                    labels = [lbl.get("name", "") for lbl in pr.get("labels", [])]
                    all_prs.append(
                        WorkItem(
                            id=f"#{pr.get('number', '')}",
                            title=pr.get("title", ""),
                            source="github",
                            url=pr.get("html_url", ""),
                            status="Merged",
                            completed_at=merged_at,
                            assignee=pr.get("user", {}).get("login", "unknown"),
                            labels=labels,
                        )
                    )
        # Otherwise search all merged PRs across the org
        elif org:
            query = f"org:{org} is:pr is:merged merged:>{config.period_start.date().isoformat()}"
            url = f"{base_url}/search/issues"
            params = {"q": query, "sort": "updated", "per_page": 30}
            resp = requests.get(url, headers=headers, params=params, timeout=15)
            if resp.ok:
                for item in resp.json().get("items", []):
                    merged_at = _parse_date(item.get("closed_at"))
                    if merged_at and _in_range(merged_at, config.period_start, config.period_end):
                        labels = [lbl.get("name", "") for lbl in item.get("labels", [])]
                        all_prs.append(
                            WorkItem(
                                id=f"#{item.get('number', '')}",
                                title=item.get("title", ""),
                                source="github",
                                url=item.get("html_url", ""),
                                status="Merged",
                                completed_at=merged_at,
                                assignee=item.get("user", {}).get("login", "unknown"),
                                labels=labels,
                            )
                        )
    except Exception as exc:
        logger.warning("[GitHub] Fetch failed: %s", exc)

    return TeamMetrics(
        source="github",
        period_start=config.period_start,
        period_end=config.period_end,
        items_completed=len(all_prs),
        notable_items=all_prs[:10],
    )


# ============================================================
# Source: Notion
# ============================================================

def fetch_notion(config: Config) -> TeamMetrics:
    """Fetch Notion page changes for the configured period."""
    api_key = config.notion.api_key
    database_id = os.getenv("NOTION_DATABASE_ID", "")

    if not api_key:
        return empty_metrics("notion", config)

    headers = {"Authorization": f"Bearer {api_key}", "Notion-Version": "2022-06-28"}
    base = "https://api.notion.com/v1"

    changed_pages: list[WorkItem] = []

    try:
        # Search for recently edited pages
        query = {"filter": {"property": "object", "value": "page"}}
        if database_id:
            query = {
                "filter": {
                    "property": "object",
                    "value": "page",
                },
                "sort": {"direction": "descending", "timestamp": "last_edited_time"},
            }
            resp = requests.post(
                f"{base}/search",
                headers=headers,
                json={"filter": query, "page_size": 50},
                timeout=15,
            )
        else:
            resp = requests.post(
                f"{base}/search",
                headers=headers,
                json={"filter": query, "page_size": 50},
                timeout=15,
            )

        if not resp.ok:
            logger.warning("[Notion] Search failed: %s", resp.text)
            return empty_metrics("notion", config)

        for page in resp.json().get("results", []):
            last_edited = _parse_date(page.get("last_edited_time"))
            if last_edited and _in_range(last_edited, config.period_start, config.period_end):
                title = "Untitled"
                props = page.get("properties", {})
                for key, val in props.items():
                    if val.get("type") == "title":
                        title = "".join(t.get("plain_text", "") for t in val.get("title", [])) or title
                        break

                changed_pages.append(
                    WorkItem(
                        id=page.get("id", ""),
                        title=title,
                        source="notion",
                        url=page.get("url", ""),
                        status="Updated",
                        completed_at=last_edited,
                    )
                )
    except Exception as exc:
        logger.warning("[Notion] Fetch failed: %s", exc)

    return TeamMetrics(
        source="notion",
        period_start=config.period_start,
        period_end=config.period_end,
        items_completed=len(changed_pages),
        notable_items=changed_pages[:10],
    )


# ============================================================
# Source: Stripe (optional — for revenue metrics)
# ============================================================

def fetch_stripe(config: Config) -> TeamMetrics:
    """Fetch key Stripe metrics for the period (MRR, churn, new customers)."""
    import stripe as stripe_lib

    api_key = config.stripe.api_key
    if not api_key:
        return empty_metrics("stripe", config)

    stripe_lib.api_key = api_key

    try:
        # MRR from active subscriptions
        subscriptions = stripe_lib.Subscription.list(
            status="active",
            limit=100,
            created={"gte": int(config.period_start.timestamp())},
        )

        mrr = 0.0
        new_customers = 0
        for sub in subscriptions.auto_paging_iter():
            mrr += (sub.items.data[0].price.unit_amount or 0) * (sub.items.data[0].quantity or 1) / 100.0
            # Simple proxy for new: created this week
            created = datetime.fromtimestamp(sub.created)
            if _in_range(created, config.period_start, config.period_end):
                new_customers += 1

        return TeamMetrics(
            source="stripe",
            period_start=config.period_start,
            period_end=config.period_end,
            items_completed=new_customers,
            notable_items=[],
            summary=f"MRR: ${mrr:,.0f} | New customers: {new_customers}",
        )
    except Exception as exc:
        logger.warning("[Stripe] Fetch failed: %s", exc)
        return empty_metrics("stripe", config)


# ============================================================
# Source: Slack (optional — #wins, #blockers channels)
# ============================================================

def fetch_slack(config: Config) -> TeamMetrics:
    """Scan Slack channels for wins and blockers (if configured)."""
    bot_token = config.slack.api_key
    if not bot_token:
        return empty_metrics("slack", config)

    headers = {"Authorization": f"Bearer {bot_token}"}
    base = "https://slack.com/api"

    highlights: list[WorkItem] = []
    risks: list[WorkItem] = []

    # Scan configured channels
    channels_raw = os.getenv("SLACK_SCAN_CHANNELS", "wins,blockers")
    channels = [c.strip() for c in channels_raw.split(",")]

    # Look back 7 days
    oldest = int((datetime.utcnow() - timedelta(days=7)).timestamp())

    for channel in channels:
        try:
            # Get channel ID
            ch_resp = requests.get(
                f"{base}/conversations.list",
                headers=headers,
                params={"types": "public_channel,private_channel"},
                timeout=15,
            )
            if not ch_resp.ok:
                continue
            channel_id = None
            for ch in ch_resp.json().get("channels", []):
                if ch.get("name") == channel:
                    channel_id = ch.get("id")
                    break
            if not channel_id:
                continue

            msgs_resp = requests.get(
                f"{base}/conversations.history",
                headers=headers,
                params={"channel": channel_id, "oldest": oldest, "limit": 50},
                timeout=15,
            )
            if not msgs_resp.ok:
                continue

            for msg in msgs_resp.json().get("messages", []):
                msg_time = datetime.fromtimestamp(float(msg.get("ts", 0)))
                if not _in_range(msg_time, config.period_start, config.period_end):
                    continue
                item = WorkItem(
                    id=msg.get("ts", ""),
                    title=msg.get("text", "")[:120],
                    source="slack",
                    url="",
                    status=channel,
                    completed_at=msg_time,
                )
                if channel == "wins":
                    highlights.append(item)
                else:
                    risks.append(item)

        except Exception as exc:
            logger.warning("[Slack] Channel %s scan failed: %s", channel, exc)

    return TeamMetrics(
        source="slack",
        period_start=config.period_start,
        period_end=config.period_end,
        items_completed=len(highlights),
        items_blocked=len(risks),
        notable_items=highlights[:5] + risks[:5],
    )


# ============================================================
# Main aggregation
# ============================================================

def empty_metrics(source: str, config: Config) -> TeamMetrics:
    return TeamMetrics(
        source=source,
        period_start=config.period_start,
        period_end=config.period_end,
    )


def aggregate(config: Optional[Config] = None) -> AggregatedData:
    """Run all enabled source fetchers and return aggregated data."""
    if config is None:
        config = load_config()

    sources: dict[str, TeamMetrics] = {}

    if config.linear.enabled:
        sources["linear"] = fetch_linear(config)

    if config.github.enabled:
        sources["github"] = fetch_github(config)

    if config.notion.enabled:
        sources["notion"] = fetch_notion(config)

    if config.stripe.enabled:
        sources["stripe"] = fetch_stripe(config)

    if config.slack.enabled:
        sources["slack"] = fetch_slack(config)

    return AggregatedData(
        period_start=config.period_start,
        period_end=config.period_end,
        sources=sources,
    )


# ============================================================
# CLI
# ============================================================

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")

    config = load_config()
    data = aggregate(config)

    output_path = Path(__file__).parent.parent / "data" / "aggregated_output.json"
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(data.to_dict(), indent=2, default=str))
    print(f"Aggregated data written to {output_path}")
    print(f"Sources collected: {list(data.sources.keys())}")
    print(f"Period: {config.period_start.date()} → {config.period_end.date()}")
