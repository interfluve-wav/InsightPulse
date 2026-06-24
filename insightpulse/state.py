"""
InsightPulse — State Store

SQLite-backed persistence for pipeline runs. The primary purpose is to detect
re-runs of the same period so we don't post duplicate Notion pages or send
duplicate stakeholder emails.

DB location: ``INSIGHTPULSE_STATE_PATH`` env var, defaulting to
``~/.insightpulse/state.db``. Parent directories and the schema are created on
first use.
"""

from __future__ import annotations

import json
import logging
import os
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

DEFAULT_STATE_PATH = Path("~/.insightpulse/state.db").expanduser()
ENV_STATE_PATH = "INSIGHTPULSE_STATE_PATH"

# Canonical column list — kept in one place so the schema and the upsert
# builder can't drift apart.
_RUN_COLUMNS: tuple[str, ...] = (
    "period_key",
    "started_at",
    "completed_at",
    "email_status",
    "log_page_id",
    "log_url",
    "subject",
    "body",
    "highlights_json",
    "risks_json",
    "next_week_json",
    "llm_provider",
    "llm_model",
    "sources_json",
)

_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS runs (
    period_key      TEXT PRIMARY KEY,
    started_at      TEXT,
    completed_at    TEXT,
    email_status    TEXT,
    log_page_id     TEXT,
    log_url         TEXT,
    subject         TEXT,
    body            TEXT,
    highlights_json TEXT,
    risks_json      TEXT,
    next_week_json  TEXT,
    llm_provider    TEXT,
    llm_model       TEXT,
    sources_json    TEXT
);
"""


def get_state_path() -> Path:
    """Return the path the state DB will be written to.

    Honors ``INSIGHTPULSE_STATE_PATH``; otherwise ``~/.insightpulse/state.db``.
    This does not touch the filesystem — tests use it to verify the resolved
    location without calling ``init_db``.
    """
    raw = os.getenv(ENV_STATE_PATH)
    if raw:
        return Path(raw).expanduser()
    return DEFAULT_STATE_PATH


def _now_iso() -> str:
    """ISO-8601 UTC timestamp, second precision."""
    return datetime.now(UTC).replace(microsecond=0).isoformat()


@contextmanager
def _connect(path: Path) -> Iterator[sqlite3.Connection]:
    """Yield a sqlite3 connection, commit on success, close always."""
    conn = sqlite3.connect(str(path))
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db(path: str | Path | None = None) -> Path:
    """Create the DB file (and parent dirs) and ensure the schema exists.

    Args:
        path: Override path. If None, uses :func:`get_state_path`.

    Returns:
        The resolved Path the DB lives at.
    """
    db_path = Path(path).expanduser() if path is not None else get_state_path()
    db_path.parent.mkdir(parents=True, exist_ok=True)

    with _connect(db_path) as conn:
        conn.executescript(_SCHEMA_SQL)

    logger.debug("State DB initialized at %s", db_path)
    return db_path


def _row_to_dict(row: sqlite3.Row | None) -> dict | None:
    if row is None:
        return None
    return dict(row)


def get_run(period_key: str) -> dict | None:
    """Fetch a run row by period_key, or None if not present."""
    db_path = get_state_path()
    if not db_path.exists():
        return None
    with _connect(db_path) as conn:
        cur = conn.execute("SELECT * FROM runs WHERE period_key = ?", (period_key,))
        return _row_to_dict(cur.fetchone())


def upsert_run(period_key: str, **fields: Any) -> None:
    """Create or update a run row.

    List and dict values in ``fields`` are JSON-serialized into the matching
    ``*_json`` column. Any other field whose name matches a known column is
    stored as-is. Unknown fields are dropped (and logged) so callers can pass
    extra metadata without breaking the schema.

    Args:
        period_key: ISO date string for the period (e.g. ``"2026-06-22"``).
        **fields: Column values to write. Common keys: ``started_at``,
            ``completed_at``, ``email_status``, ``log_page_id``, ``log_url``,
            ``subject``, ``body``, ``highlights`` (list), ``risks`` (list),
            ``next_week`` (list), ``sources`` (list), ``llm_provider``,
            ``llm_model``.
    """
    json_map = {
        "highlights": "highlights_json",
        "risks": "risks_json",
        "next_week": "next_week_json",
        "sources": "sources_json",
    }

    # Map caller-friendly keys to real columns and serialize as needed.
    values: dict[str, Any] = {}
    for key, val in fields.items():
        if key in json_map:
            values[json_map[key]] = json.dumps(val)
        elif key in _RUN_COLUMNS:
            values[key] = val
        else:
            logger.debug("upsert_run: dropping unknown field %r", key)

    # Default started_at if not provided and this looks like a fresh insert
    if "started_at" not in values:
        values["started_at"] = _now_iso()

    columns = ["period_key"] + list(values.keys())
    placeholders = ", ".join(["?"] * len(columns))
    col_list = ", ".join(columns)
    params = [period_key] + [values[c] for c in values]

    sql = f"INSERT OR REPLACE INTO runs ({col_list}) VALUES ({placeholders})"

    db_path = get_state_path()
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with _connect(db_path) as conn:
        # Make sure the schema exists even if the user calls upsert_run first.
        conn.executescript(_SCHEMA_SQL)
        conn.execute(sql, params)


def mark_started(
    period_key: str,
    llm_provider: str | None = None,
    llm_model: str | None = None,
) -> None:
    """Record that a run for ``period_key`` has begun.

    Sets ``started_at`` to the current UTC time. The run is created or updated,
    so this is safe to call multiple times for the same period.
    """
    fields: dict[str, Any] = {"started_at": _now_iso()}
    if llm_provider is not None:
        fields["llm_provider"] = llm_provider
    if llm_model is not None:
        fields["llm_model"] = llm_model
    upsert_run(period_key, **fields)


def mark_completed(
    period_key: str,
    *,
    subject: str,
    body: str,
    highlights: list[str],
    risks: list[str],
    next_week: list[str],
    sources: list[str],
    email_status: str = "skipped",
    log_page_id: str | None = None,
    log_url: str | None = None,
) -> None:
    """Record a successful run completion.

    Convenience wrapper around :func:`upsert_run` that fills in the most
    common fields. ``completed_at`` is set to the current UTC time.
    Preserves any existing ``started_at`` and ``llm_provider`` /
    ``llm_model`` already on the row so a ``mark_started`` + later
    ``mark_completed`` flow does not clobber the start time.
    """
    existing = get_run(period_key)
    fields: dict[str, Any] = {
        "completed_at": _now_iso(),
        "email_status": email_status,
        "log_page_id": log_page_id,
        "log_url": log_url,
        "subject": subject,
        "body": body,
        "highlights": highlights,
        "risks": risks,
        "next_week": next_week,
        "sources": sources,
    }
    # Preserve started_at and LLM metadata from the prior row, if any.
    for preserve in ("started_at", "llm_provider", "llm_model"):
        if existing and existing.get(preserve) is not None:
            fields[preserve] = existing[preserve]
    upsert_run(period_key, **fields)


def run_exists_with_log(period_key: str) -> bool:
    """True if a run for ``period_key`` exists and has a Notion log page id."""
    row = get_run(period_key)
    if row is None:
        return False
    return bool(row.get("log_page_id"))


def list_runs(limit: int = 20) -> list[dict]:
    """Return the most recent runs, newest first.

    Ordered by ``started_at`` descending. Returns an empty list if the DB
    file does not exist yet.
    """
    db_path = get_state_path()
    if not db_path.exists():
        return []
    with _connect(db_path) as conn:
        cur = conn.execute("SELECT * FROM runs ORDER BY started_at DESC LIMIT ?", (limit,))
        return [_row_to_dict(row) for row in cur.fetchall()]


__all__ = [
    "get_state_path",
    "init_db",
    "get_run",
    "upsert_run",
    "mark_started",
    "mark_completed",
    "run_exists_with_log",
    "list_runs",
]
