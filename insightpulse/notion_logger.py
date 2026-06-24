"""
InsightPulse — Notion Logger

Logs generated updates to a Notion page as a historical record.
This lets teams keep a running log of all weekly updates in Notion.
"""

from __future__ import annotations

import logging
import os
from datetime import UTC, datetime

import requests

from insightpulse.config import load_config

logger = logging.getLogger(__name__)

NOTION_BASE = "https://api.notion.com/v1"
# Bump when Notion API changes; tested up to 2022-06-28.
NOTION_VERSION = "2022-06-28"


def _notion_headers(api_key: str) -> dict:
    return {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "Notion-Version": NOTION_VERSION,
    }


def log_to_notion(
    subject: str,
    highlights: list[str],
    risks: list[str],
    next_week: list[str],
    sources_used: list[str],
    page_id: str | None = None,
    api_key: str | None = None,
    title_prefix: str = "",
) -> str | None:
    """
    Append a weekly update as a new Notion page under the configured log page.

    Args:
        subject: Subject line of the email
        highlights, risks, next_week: Bullet content
        sources_used: List of data sources that had data this week
        page_id: Override the log page ID
        api_key: Override the API key
        title_prefix: Optional prefix for the page title (e.g. "[TEST] ")

    Returns:
        The created Notion page ID if successful, None otherwise.
    """
    config = load_config()
    pid = page_id or config.notion_log_page_id
    if not pid:
        logger.warning("No NOTION_LOG_PAGE_ID configured — skipping Notion log")
        return None

    key = api_key or config.notion.api_key
    if not key:
        logger.warning("No NOTION_API_KEY configured — skipping Notion log")
        return None

    # Build bullet blocks for each section
    def section_block(title: str, items: list[str]) -> list[dict]:
        blocks = [
            {
                "object": "block",
                "type": "heading_2",
                "heading_2": {"rich_text": [{"type": "text", "text": {"content": title}}]},
            }
        ]
        for item in items:
            blocks.append(
                {
                    "object": "block",
                    "type": "bulleted_list_item",
                    "bulleted_list_item": {
                        "rich_text": [{"type": "text", "text": {"content": item}}]
                    },
                }
            )
        return blocks

    # Week date as title
    week_date = datetime.now(UTC).strftime("%B %d, %Y")
    page_title = f"{title_prefix}Week of {week_date}".strip()
    children = [
        {
            "object": "block",
            "type": "heading_1",
            "heading_1": {
                "rich_text": [{"type": "text", "text": {"content": f"{page_title} — {subject}"}}]
            },
        },
        *section_block("Highlights", highlights),
        *section_block("Risks", risks),
        *section_block("Next Week", next_week),
        {
            "object": "block",
            "type": "paragraph",
            "paragraph": {
                "rich_text": [
                    {
                        "type": "text",
                        "text": {
                            "content": f"Data sources: {', '.join(sources_used) if sources_used else 'None configured'}",
                        },
                        "annotations": {"italic": True, "color": "gray"},
                    }
                ]
            },
        },
    ]

    try:
        create_url = f"{NOTION_BASE}/pages"
        payload = {
            "parent": {"page_id": pid},
            "properties": {
                "title": {
                    "title": [
                        {"type": "text", "text": {"content": page_title}},
                    ]
                }
            },
            "children": children,
        }

        resp = requests.post(create_url, headers=_notion_headers(key), json=payload, timeout=15)
        resp.raise_for_status()
        result = resp.json()

        logger.info("Notion page created: %s", result.get("url", ""))
        return result.get("id")

    except requests.HTTPError as exc:
        logger.error("Notion API error: %s — %s", exc, exc.response.text)
        return None
    except Exception as exc:
        logger.error("Failed to log to Notion: %s", exc)
        return None


def create_log_database(parent_page_id: str, api_key: str | None = None) -> str | None:
    """
    Create a new Notion database under parent_page_id for logging InsightPulse updates.
    Returns the database ID.
    """
    config = load_config()
    key = api_key or config.notion.api_key
    if not key:
        raise ValueError("NOTION_API_KEY required to create a database")

    create_url = f"{NOTION_BASE}/databases"

    payload = {
        "parent": {"page_id": parent_page_id},
        "title": [{"type": "text", "text": {"content": "InsightPulse Weekly Updates"}}],
        "properties": {
            "Name": {"title": {}},
            "Week Of": {"date": {}},
            "Sources": {
                "multi_select": {
                    "options": [
                        {"name": "Linear", "color": "blue"},
                        {"name": "GitHub", "color": "gray"},
                        {"name": "Notion", "color": "default"},
                        {"name": "Stripe", "color": "green"},
                        {"name": "Slack", "color": "purple"},
                    ]
                }
            },
            "Highlights Count": {"number": {"format": "number"}},
            "Status": {
                "select": {
                    "options": [
                        {"name": "Sent", "color": "green"},
                        {"name": "Draft", "color": "yellow"},
                        {"name": "Failed", "color": "red"},
                    ]
                }
            },
        },
    }

    resp = requests.post(create_url, headers=_notion_headers(key), json=payload, timeout=15)
    resp.raise_for_status()
    db = resp.json()
    logger.info("Created Notion database: %s", db.get("url"))
    return db.get("id")


def create_log_database_cli(parent_page_id: str | None = None) -> str | None:
    """CLI entry point: resolves parent_page_id from arg or NOTION_LOG_PAGE_ID env,
    calls create_log_database, prints the new DB id + URL. Returns the DB id or None.
    """
    pid = parent_page_id or os.getenv("NOTION_LOG_PAGE_ID")
    if not pid:
        print(
            "ERROR: No parent page id provided and NOTION_LOG_PAGE_ID is not set. "
            "Pass one as an argument or set it in your .env file."
        )
        return None

    try:
        db_id = create_log_database(parent_page_id=pid)
    except requests.HTTPError as exc:
        print(f"ERROR: Notion API error: {exc} — {getattr(exc.response, 'text', '')}")
        return None
    except Exception as exc:
        print(f"ERROR: Failed to create Notion database: {exc}")
        return None

    if not db_id:
        print("ERROR: Notion database creation returned no id.")
        return None

    # Build the workspace URL — Notion page ids are 32-char hex w/ optional dashes
    url = f"https://www.notion.so/{db_id.replace('-', '')}"
    print("Created Notion database ✓")
    print(f"  id:  {db_id}")
    print(f"  url: {url}")
    print()
    print("Add this to your .env to log updates here:")
    print(f"  NOTION_LOG_PAGE_ID={db_id}")
    return db_id


if __name__ == "__main__":
    import argparse
    import sys

    parser = argparse.ArgumentParser(
        description="Create a Notion database for logging InsightPulse weekly updates."
    )
    parser.add_argument(
        "parent_page_id",
        nargs="?",
        default=None,
        help="Notion page id to create the database under. "
        "Falls back to NOTION_LOG_PAGE_ID env var.",
    )
    args = parser.parse_args()

    result = create_log_database_cli(parent_page_id=args.parent_page_id)
    sys.exit(0 if result else 1)
