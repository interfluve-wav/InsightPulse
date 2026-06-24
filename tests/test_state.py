"""Tests for InsightPulse state store."""

from __future__ import annotations

import json

import pytest

from insightpulse import state


@pytest.fixture
def state_dir(tmp_path, monkeypatch):
    """Point INSIGHTPULSE_STATE_PATH at a per-test temp file."""
    db_path = tmp_path / "state.db"
    monkeypatch.setenv("INSIGHTPULSE_STATE_PATH", str(db_path))
    return db_path


def test_init_db_creates_file(state_dir):
    assert not state_dir.exists()
    returned = state.init_db()
    assert returned == state_dir
    assert state_dir.exists()
    # The schema should be there
    import sqlite3

    conn = sqlite3.connect(str(state_dir))
    try:
        cur = conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='runs'")
        assert cur.fetchone() is not None
    finally:
        conn.close()


def test_upsert_and_get_run(state_dir):
    state.init_db()
    state.upsert_run(
        "2026-06-22",
        started_at="2026-06-22T10:00:00",
        completed_at="2026-06-22T10:05:00",
        email_status="sent",
        log_page_id="notion-page-abc",
        log_url="https://notion.so/abc",
        subject="Weekly Update — week of Jun 22",
        body="Hello stakeholders,\n\n...",
        highlights=["Shipped feature X", "Closed 12 issues"],
        risks=["API rate limits approaching"],
        next_week=["Launch v2", "Hire engineer"],
        sources=["linear", "github", "notion"],
        llm_provider="fireworks",
        llm_model="deepseek-v3",
    )

    row = state.get_run("2026-06-22")
    assert row is not None
    assert row["period_key"] == "2026-06-22"
    assert row["started_at"] == "2026-06-22T10:00:00"
    assert row["completed_at"] == "2026-06-22T10:05:00"
    assert row["email_status"] == "sent"
    assert row["log_page_id"] == "notion-page-abc"
    assert row["log_url"] == "https://notion.so/abc"
    assert row["subject"] == "Weekly Update — week of Jun 22"
    assert row["body"].startswith("Hello stakeholders")
    assert row["llm_provider"] == "fireworks"
    assert row["llm_model"] == "deepseek-v3"
    # JSON-serialized list fields round-trip
    assert json.loads(row["highlights_json"]) == ["Shipped feature X", "Closed 12 issues"]
    assert json.loads(row["risks_json"]) == ["API rate limits approaching"]
    assert json.loads(row["next_week_json"]) == ["Launch v2", "Hire engineer"]
    assert json.loads(row["sources_json"]) == ["linear", "github", "notion"]


def test_get_run_missing_returns_none(state_dir):
    state.init_db()
    assert state.get_run("2099-01-01") is None
    # And before init_db
    state_dir.unlink()
    assert state.get_run("2026-06-22") is None


def test_run_exists_with_log_false_then_true(state_dir):
    state.init_db()
    period = "2026-06-22"
    # No row yet
    assert state.run_exists_with_log(period) is False

    # Row exists, but no log_page_id
    state.upsert_run(period, subject="Test")
    assert state.run_exists_with_log(period) is False

    # Now set log_page_id
    state.upsert_run(period, log_page_id="notion-xyz")
    assert state.run_exists_with_log(period) is True


def test_list_runs_orders_by_started_at(state_dir):
    state.init_db()
    state.upsert_run("2026-06-08", started_at="2026-06-08T10:00:00", subject="Week 1")
    state.upsert_run("2026-06-22", started_at="2026-06-22T10:00:00", subject="Week 3")
    state.upsert_run("2026-06-15", started_at="2026-06-15T10:00:00", subject="Week 2")

    runs = state.list_runs()
    assert len(runs) == 3
    # Newest first
    assert runs[0]["period_key"] == "2026-06-22"
    assert runs[1]["period_key"] == "2026-06-15"
    assert runs[2]["period_key"] == "2026-06-08"

    # limit honored
    assert len(state.list_runs(limit=1)) == 1
    assert state.list_runs(limit=1)[0]["period_key"] == "2026-06-22"


def test_upsert_serializes_lists(state_dir):
    state.init_db()
    state.upsert_run(
        "2026-06-22",
        highlights=["a", "b", "c"],
        risks=["r1"],
        next_week=["n1", "n2"],
        sources=["linear"],
    )
    row = state.get_run("2026-06-22")
    assert json.loads(row["highlights_json"]) == ["a", "b", "c"]
    assert json.loads(row["risks_json"]) == ["r1"]
    assert json.loads(row["next_week_json"]) == ["n1", "n2"]
    assert json.loads(row["sources_json"]) == ["linear"]

    # Upsert again with updated list — should overwrite, not append
    state.upsert_run("2026-06-22", highlights=["x"])
    row2 = state.get_run("2026-06-22")
    assert json.loads(row2["highlights_json"]) == ["x"]


def test_init_db_with_env_var(tmp_path, monkeypatch):
    db_path = tmp_path / "env_state.db"
    monkeypatch.setenv("INSIGHTPULSE_STATE_PATH", str(db_path))

    # get_state_path() should reflect the env var
    assert state.get_state_path() == db_path

    returned = state.init_db()
    assert returned == db_path
    assert db_path.exists()


def test_mark_completed_sets_all_fields(state_dir):
    state.init_db()
    period = "2026-06-22"
    state.upsert_run(period, started_at="2026-06-22T09:00:00", llm_provider="fireworks")

    state.mark_completed(
        period,
        subject="Final update",
        body="Body content",
        highlights=["h1", "h2"],
        risks=["r1"],
        next_week=["n1"],
        sources=["linear", "github"],
        email_status="sent",
        log_page_id="notion-abc",
        log_url="https://notion.so/abc",
    )

    row = state.get_run(period)
    assert row["completed_at"] is not None
    # started_at is preserved
    assert row["started_at"] == "2026-06-22T09:00:00"
    assert row["email_status"] == "sent"
    assert row["log_page_id"] == "notion-abc"
    assert row["log_url"] == "https://notion.so/abc"
    assert row["subject"] == "Final update"
    assert row["body"] == "Body content"
    assert json.loads(row["highlights_json"]) == ["h1", "h2"]
    assert json.loads(row["risks_json"]) == ["r1"]
    assert json.loads(row["next_week_json"]) == ["n1"]
    assert json.loads(row["sources_json"]) == ["linear", "github"]
    # LLM provider from the earlier upsert is still there
    assert row["llm_provider"] == "fireworks"
