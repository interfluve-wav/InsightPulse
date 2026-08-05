"""Tests for the InsightPulse FastAPI service."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient

from insightpulse.version import __version__

# Re-exported for convenience in tests that need to set the token explicitly.
TEST_API_TOKEN = "test-bearer-token-min-16chars-please-rotate"


# ---------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------


@pytest.fixture
def state_db(monkeypatch, tmp_path):
    """Point the state store at a fresh tmp file so tests don't pollute ~."""
    db_path = tmp_path / "test_state.db"
    monkeypatch.setenv("INSIGHTPULSE_STATE_PATH", str(db_path))
    return db_path


@pytest.fixture
def stub_pipeline(monkeypatch):
    """Replace run_pipeline_sync with a no-op that records its kwargs."""
    from insightpulse import api

    captured: list[dict[str, Any]] = []

    def fake_run_pipeline_sync(*args, **kwargs):
        captured.append(kwargs)
        return {
            "period_key": "2026-06-22",
            "period_start": "2026-06-22T00:00:00",
            "period_end": "2026-06-28T23:59:59",
            "subject": "Update — week of Jun 22",
            "body": "Hi,\n\nWhat shipped\n  — thing one\n\n— the team",
            "highlights": ["thing one"],
            "risks": [],
            "next_week": [],
            "sources": [],
            "email_sent": True,
            "log_page_id": None,
            "log_url": None,
            "live_test": kwargs.get("live_test", False),
            "dry_run": kwargs.get("dry_run", False),
        }

    monkeypatch.setattr(api, "run_pipeline_sync", fake_run_pipeline_sync)
    return captured


# ---------------------------------------------------------------------
# Auth
# ---------------------------------------------------------------------


def test_api_requires_bearer_token():
    from insightpulse import api

    with TestClient(api.app) as c:
        r = c.get("/runs")
    assert r.status_code == 401
    assert "Bearer" in r.json()["detail"]


def test_api_rejects_invalid_bearer():
    from insightpulse import api

    with TestClient(api.app) as c:
        r = c.get(
            "/runs",
            headers={"Authorization": "Bearer wrong-token-also-32-chars-long"},
        )
    assert r.status_code == 401
    assert "Invalid" in r.json()["detail"]


def test_api_accepts_valid_bearer(state_db):
    from insightpulse import api

    with TestClient(api.app) as c:
        r = c.get(
            "/runs",
            headers={"Authorization": f"Bearer {TEST_API_TOKEN}"},
        )
    assert r.status_code == 200


def test_api_health_skips_auth():
    from insightpulse import api

    with TestClient(api.app) as c:
        r = c.get("/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok", "version": __version__}


# ---------------------------------------------------------------------
# Web UI
# ---------------------------------------------------------------------


def test_root_serves_web_ui_html():
    """The single-page web UI is served at / without auth."""
    from pathlib import Path

    from insightpulse import api

    with TestClient(api.app) as c:
        r = c.get("/")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/html")
    body = r.text
    assert "<!DOCTYPE html>" in body
    assert "InsightPulse" in body
    # The HTML should reference the API client (vanilla JS in the file)
    assert "Authorization" in body  # the bearer-token JS code
    # The actual UI file exists on disk
    assert (Path(api.__file__).parent / "webui" / "index.html").exists()


def test_index_html_alias_serves_same_ui():
    from insightpulse import api

    with TestClient(api.app) as c:
        r1 = c.get("/")
        r2 = c.get("/index.html")
    assert r1.status_code == 200
    assert r2.status_code == 200
    assert r1.text == r2.text


def test_api_ready_skips_auth(state_db, monkeypatch):
    from insightpulse import api

    def fake_run_doctor(config):
        return {
            "env": {"name": "env", "status": "ok", "message": "ok"},
            "llm": {"name": "llm", "status": "ok", "message": "ok"},
            "summary": {"ok": 2, "warning": 0, "error": 0, "skipped": 0},
        }

    monkeypatch.setattr(api._doctor, "run_doctor", fake_run_doctor)

    with TestClient(api.app) as c:
        r = c.get("/ready")
    assert r.status_code == 200
    assert r.json()["summary"]["error"] == 0


# ---------------------------------------------------------------------
# Health & metadata
# ---------------------------------------------------------------------


def test_app_metadata():
    from insightpulse import api

    assert api.app.title == "InsightPulse"
    assert api.app.version == __version__


# ---------------------------------------------------------------------
# Readiness
# ---------------------------------------------------------------------


def test_ready_runs_doctor(monkeypatch, state_db):
    from insightpulse import api

    def fake_run_doctor(config):
        return {
            "env": {"name": "env", "status": "ok", "message": "ok"},
            "llm": {"name": "llm", "status": "ok", "message": "ok"},
            "summary": {"ok": 2, "warning": 0, "error": 0, "skipped": 0},
        }

    monkeypatch.setattr(api._doctor, "run_doctor", fake_run_doctor)

    with TestClient(api.app) as c:
        r = c.get("/ready", headers={"Authorization": f"Bearer {TEST_API_TOKEN}"})
    assert r.status_code == 200
    body = r.json()
    assert "summary" in body
    assert body["summary"]["error"] == 0


# ---------------------------------------------------------------------
# /runs list / get / resend
# ---------------------------------------------------------------------


def test_list_runs_empty(state_db):
    from insightpulse import api

    with TestClient(api.app) as c:
        r = c.get("/runs", headers={"Authorization": f"Bearer {TEST_API_TOKEN}"})
    assert r.status_code == 200
    assert r.json() == []


def test_get_run_missing(state_db):
    from insightpulse import api

    with TestClient(api.app) as c:
        r = c.get(
            "/runs/2026-01-01",
            headers={"Authorization": f"Bearer {TEST_API_TOKEN}"},
        )
    assert r.status_code == 404


def test_resend_run_missing(state_db):
    from insightpulse import api

    with TestClient(api.app) as c:
        r = c.post(
            "/runs/2026-01-01/resend",
            json={},
            headers={"Authorization": f"Bearer {TEST_API_TOKEN}"},
        )
    assert r.status_code == 404


# ---------------------------------------------------------------------
# /runs create
# ---------------------------------------------------------------------


def test_create_run_returns_202(state_db, stub_pipeline):
    from insightpulse import api

    with TestClient(api.app) as c:
        r = c.post(
            "/runs",
            json={},
            headers={"Authorization": f"Bearer {TEST_API_TOKEN}"},
        )
    assert r.status_code == 202
    body = r.json()
    assert set(body.keys()) >= {"id", "status", "period_start", "period_end"}
    assert body["status"] == "started"
    assert body["id"]
    assert len(stub_pipeline) == 1
    assert stub_pipeline[0]["dry_run"] is False
    assert stub_pipeline[0]["live_test"] is False


def test_create_run_dry_run(state_db, stub_pipeline):
    from insightpulse import api

    with TestClient(api.app) as c:
        r = c.post(
            "/runs",
            json={"dry_run": True},
            headers={"Authorization": f"Bearer {TEST_API_TOKEN}"},
        )
    assert r.status_code == 202
    body = r.json()
    assert body["status"] == "started"
    assert len(stub_pipeline) == 1
    assert stub_pipeline[0]["dry_run"] is True
    assert stub_pipeline[0]["live_test"] is False


def test_create_run_requires_auth(state_db, stub_pipeline):
    from insightpulse import api

    with TestClient(api.app) as c:
        r = c.post("/runs", json={})  # no auth header
    assert r.status_code == 401
    # The stub must not have been called
    assert len(stub_pipeline) == 0
