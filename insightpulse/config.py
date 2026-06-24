"""InsightPulse — configuration loading and validation."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path

from dotenv import load_dotenv

# Force reload so local .env always wins over stale env vars — but allow tests
# to opt out via INSIGHTPULSE_SKIP_DOTENV=1 so monkeypatched env vars survive.
if os.getenv("INSIGHTPULSE_SKIP_DOTENV", "").lower() not in ("1", "true", "yes", "on"):
    load_dotenv(override=True)

PROJECT_ROOT = Path(__file__).parent.parent


def _get(env_var: str, default: str | None = None) -> str | None:
    val = os.getenv(env_var, default)
    return val if val not in (None, "") else None


# ---------- LLM (module-level only for reference; Config uses default_factory) ----------
# Keep these for backward-compat re-exports / logging. The Config dataclass below
# reads env vars dynamically on each ``Config()`` instantiation.
LLM_PROVIDER_DEFAULT = "fireworks"
LLM_MODEL_DEFAULT = "deepseek-v3"


# ---------- Date range ----------
def get_week_range() -> tuple[datetime, datetime]:
    """Returns the start (Monday) and end (Sunday) of current week UTC."""
    today = datetime.now(UTC)
    start = today - timedelta(days=today.weekday())
    end = start + timedelta(days=6)
    return start.replace(hour=0, minute=0, second=0, microsecond=0), end.replace(
        hour=23, minute=59, second=59, microsecond=999999
    )


# ---------- Data sources ----------
@dataclass
class SourceConfig:
    enabled: bool
    # Auth / identifiers — set to None if not configured
    api_key: str | None = None
    extra: dict = field(default_factory=dict)


@dataclass
class Config:
    # LLM — re-read on each construction so monkeypatched env vars work in tests
    llm_provider: str = field(default_factory=lambda: _get("LLM_PROVIDER") or LLM_PROVIDER_DEFAULT)
    llm_model: str = field(default_factory=lambda: _get("LLM_MODEL") or LLM_MODEL_DEFAULT)
    fireworks_api_key: str | None = field(default_factory=lambda: _get("FIREWORKS_API_KEY"))
    mistral_api_key: str | None = field(default_factory=lambda: _get("MISTRAL_API_KEY"))
    groq_api_key: str | None = field(default_factory=lambda: _get("GROQ_API_KEY"))

    # Sources
    linear: SourceConfig = field(
        default_factory=lambda: SourceConfig(
            enabled=_get("LINEAR_API_KEY") is not None,
            api_key=_get("LINEAR_API_KEY"),
            extra={"team_id": _get("LINEAR_TEAM_ID")},
        )
    )
    github: SourceConfig = field(
        default_factory=lambda: SourceConfig(
            enabled=_get("GITHUB_TOKEN") is not None,
            api_key=_get("GITHUB_TOKEN"),
            extra={
                "repos": [r.strip() for r in (_get("GITHUB_REPOS") or "").split(",") if r.strip()],
                "org": _get("GITHUB_ORG"),
            },
        )
    )
    notion: SourceConfig = field(
        default_factory=lambda: SourceConfig(
            enabled=_get("NOTION_API_KEY") is not None,
            api_key=_get("NOTION_API_KEY"),
            extra={
                "database_id": _get("NOTION_DATABASE_ID"),
                "lookback_days": int(_get("NOTION_LOOKBACK_DAYS") or "14"),
            },
        )
    )
    stripe: SourceConfig = field(
        default_factory=lambda: SourceConfig(
            enabled=_get("STRIPE_API_KEY") is not None,
            api_key=_get("STRIPE_API_KEY"),
        )
    )
    slack: SourceConfig = field(
        default_factory=lambda: SourceConfig(
            enabled=_get("SLACK_BOT_TOKEN") is not None,
            api_key=_get("SLACK_BOT_TOKEN"),
            extra={
                "channels": [
                    c.strip() for c in (_get("SLACK_SCAN_CHANNELS") or "wins,blockers").split(",")
                ],
            },
        )
    )

    # Email — re-read on each construction
    gmail_from: str = field(default_factory=lambda: _get("GMAIL_FROM") or "")
    email_from: str = field(default_factory=lambda: _get("EMAIL_FROM") or "")
    email_recipients: list[str] = field(
        default_factory=lambda: [
            r.strip() for r in (_get("EMAIL_RECIPIENTS") or "").split(",") if r.strip()
        ]
    )
    gmail_app_password: str | None = field(default_factory=lambda: _get("GMAIL_APP_PASSWORD"))

    # Notion log
    notion_log_page_id: str | None = field(default_factory=lambda: _get("NOTION_LOG_PAGE_ID"))

    # Derived
    period_start: datetime = field(default_factory=lambda: get_week_range()[0])
    period_end: datetime = field(default_factory=lambda: get_week_range()[1])


def load_config() -> Config:
    return Config()
