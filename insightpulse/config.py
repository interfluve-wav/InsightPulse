"""InsightPulse — configuration loading and validation."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv

# ---------- Config loading ----------
load_dotenv()

PROJECT_ROOT = Path(__file__).parent.parent


def _get(env_var: str, default: Optional[str] = None) -> Optional[str]:
    val = os.getenv(env_var, default)
    return val if val not in (None, "") else None


# ---------- LLM ----------
LLM_PROVIDER: str = os.getenv("LLM_PROVIDER", "fireworks")  # fireworks | mistral | groq
LLM_MODEL: str = os.getenv("LLM_MODEL", "deepseek-v3")
FIREWORKS_API_KEY: Optional[str] = _get("FIREWORKS_API_KEY")
MISTRAL_API_KEY: Optional[str] = _get("MISTRAL_API_KEY")
GROQ_API_KEY: Optional[str] = _get("GROQ_API_KEY")

# ---------- Date range ----------
def get_week_range() -> tuple[datetime, datetime]:
    """Returns the start (Monday) and end (Sunday) of current week UTC."""
    today = datetime.utcnow()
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
    api_key: Optional[str] = None
    extra: dict = field(default_factory=dict)


@dataclass
class Config:
    # LLM
    llm_provider: str = LLM_PROVIDER  # fireworks | mistral | groq
    llm_model: str = LLM_MODEL
    fireworks_api_key: Optional[str] = FIREWORKS_API_KEY
    mistral_api_key: Optional[str] = MISTRAL_API_KEY
    groq_api_key: Optional[str] = GROQ_API_KEY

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
            extra={"repos": _get("GITHUB_REPOS")},
        )
    )
    notion: SourceConfig = field(
        default_factory=lambda: SourceConfig(
            enabled=_get("NOTION_API_KEY") is not None,
            api_key=_get("NOTION_API_KEY"),
            extra={"database_id": _get("NOTION_DATABASE_ID")},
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
            extra={"channels": _get("SLACK_SCAN_CHANNELS")},
        )
    )

    # Email
    gmail_from: str = _get("GMAIL_FROM") or ""
    email_from: str = _get("EMAIL_FROM") or ""  # Resend verified sender
    email_recipients: list[str] = field(
        default_factory=lambda: [
            r.strip() for r in (_get("EMAIL_RECIPIENTS") or "").split(",") if r.strip()
        ]
    )
    gmail_app_password: Optional[str] = _get("GMAIL_APP_PASSWORD")

    # Notion log
    notion_log_page_id: Optional[str] = _get("NOTION_LOG_PAGE_ID")

    # Derived
    period_start: datetime = field(default_factory=lambda: get_week_range()[0])
    period_end: datetime = field(default_factory=lambda: get_week_range()[1])


def load_config() -> Config:
    return Config()
