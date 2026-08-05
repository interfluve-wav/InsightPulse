"""Tests for the InsightPulse CLI.

The CLI is a thin shell over ``insightpulse.pipeline.run_pipeline`` and the
``state`` / ``notion_logger`` modules. These tests stub the heavy operations
(monkeypatch) and assert that the right call sites fire in the right order.
"""

from __future__ import annotations

import json
import os
from unittest.mock import patch

import pytest

# ============================================================
# Helpers
# ============================================================


def _fake_run_result(**overrides) -> dict:
    """Return a synthetic pipeline result dict."""
    base = {
        "period_key": "2026-06-22",
        "period_start": "2026-06-22T00:00:00",
        "period_end": "2026-06-28T23:59:59.999999",
        "subject": "Update from the team — week of Jun 22",
        "body": "Hi,\n\nSlow week.\n\n— the team",
        "highlights": ["Slow week."],
        "risks": [],
        "next_week": [],
        "sources": ["notion"],
        "email_sent": True,
        "log_page_id": "notion-abc",
        "log_url": "https://www.notion.so/notionabc",
        "live_test": False,
        "dry_run": False,
    }
    base.update(overrides)
    return base


# ============================================================
# 1. cmd_run --dry-run
# ============================================================


def test_cmd_run_dry_run_skips_email_and_notion(capsys, monkeypatch):
    from insightpulse import cli, pipeline

    with patch.object(
        pipeline,
        "run_pipeline",
        return_value=_fake_run_result(
            dry_run=True,
            email_sent=False,
            log_page_id=None,
            log_url=None,
            subject="Update from the team — week of Jun 22",
            body="Hi,\n\nSlow week.\n\n— the team",
        ),
    ):
        ok = cli.cmd_run(dry_run=True)

    assert ok is True
    captured = capsys.readouterr()
    assert "Generated update" in captured.out
    assert "Dry run" in captured.out
    # Email/Notion were NOT called (no print for them)
    assert "Email sent" not in captured.out
    assert "Notion page created" not in captured.out


# ============================================================
# 2. cmd_run --live-test prefixes subject
# ============================================================


def test_cmd_run_live_test_prefixes_subject(capsys, monkeypatch):
    from insightpulse import cli, pipeline

    captured_kwargs: list[dict] = []

    def fake_run_pipeline(**kwargs):
        captured_kwargs.append(kwargs)
        return _fake_run_result(live_test=True, subject="[TEST] Update from the team")

    with patch.object(pipeline, "run_pipeline", side_effect=fake_run_pipeline):
        cli.cmd_run(live_test=True)

    assert captured_kwargs[0]["live_test"] is True
    out = capsys.readouterr().out
    assert "[TEST] Update" in out


# ============================================================
# 3. cmd_run happy path
# ============================================================


def test_cmd_run_happy_path_prints_email_and_notion(capsys, monkeypatch):
    from insightpulse import cli, pipeline

    with patch.object(pipeline, "run_pipeline", return_value=_fake_run_result()):
        ok = cli.cmd_run()

    assert ok is True
    out = capsys.readouterr().out
    assert "Email sent" in out
    assert "Notion page created" in out


# ============================================================
# 4. cmd_score-leads with a 5-row fixture
# ============================================================


def test_cmd_score_leads_with_minimal_fixture(tmp_path, capsys):
    """Score a 5-row yhat-format CSV and assert tiers + saved CSV path."""
    pd = pytest.importorskip("pandas")

    from insightpulse import cli

    csv_path = tmp_path / "leads.csv"
    df = pd.DataFrame(
        {
            "name": ["A", "B", "C", "D", "E"],
            "mail": ["a@x", "b@x", "c@x", "d@x", "e@x"],
            "company_size": ["1000-10000", "1-10", "251-1000", "11-50", "1000-10000"],
            "acquisition_channel": [
                "Paid Leads",
                "Organic",
                "Paid Leads",
                "Referral",
                "Paid Leads",
            ],
            "industry": [
                "Financial Services",
                "Retail",
                "Web & Internet",
                "Healthcare",
                "Financial Services",
            ],
            "converted": [0, 0, 1, 0, 0],
            "attended_webinar": [1, 0, 1, 0, 1],
            "registered_for_webinar": [1, 0, 1, 0, 1],
            "completed_form": [1, 0, 1, 0, 1],
            "visited_pricing": [1, 0, 1, 0, 1],
        }
    )
    df.to_csv(csv_path, index=False)

    ok = cli.cmd_score_leads(str(csv_path))
    assert ok is True

    out = capsys.readouterr().out
    # Output contains the tier summary table and the top 10 list header
    assert "TIER" in out
    assert "TOP 10 ENTERPRISE LEADS" in out
    # Saved CSV exists
    saved = tmp_path / "leads_scored.csv"
    assert saved.exists()
    saved_df = pd.read_csv(saved)
    assert "icp_score" in saved_df.columns
    assert "tier" in saved_df.columns
    # The "A" row (Paid Leads + 1000-10000 + Financial Services) should score
    # into the enterprise tier
    a_row = saved_df[saved_df["name"] == "A"].iloc[0]
    assert a_row["tier"] == "enterprise"


# ============================================================
# 5. cmd_init-log with mocked create_log_database
# ============================================================


def test_cmd_init_log_calls_create_log_database(monkeypatch, capsys):
    from insightpulse import cli, notion_logger

    monkeypatch.setattr(
        notion_logger,
        "create_log_database_cli",
        lambda parent_page_id=None: "fake-db-id-1234",
    )
    ok = cli.cmd_init_log(parent_page_id="parent-1234")
    assert ok is True
    # The underlying CLI prints; we just check no crash.


# ============================================================
# 6. cmd_history with seeded state
# ============================================================


def test_cmd_history_prints_seeded_run(tmp_path, monkeypatch, capsys):
    from insightpulse import cli, state

    db_path = tmp_path / "state.db"
    # Point the env var at the test DB BEFORE seeding, so state.init_db() and
    # cli.cmd_history() both resolve to the same file.
    monkeypatch.setenv("INSIGHTPULSE_STATE_PATH", str(db_path))
    state.init_db()
    state.upsert_run(
        "2026-06-22",
        started_at="2026-06-22T10:00:00",
        completed_at="2026-06-22T10:05:00",
        subject="Update from the team — week of Jun 22",
        email_status="sent",
        log_page_id="notion-abc",
    )

    ok = cli.cmd_history(limit=10)
    assert ok is True
    out = capsys.readouterr().out
    assert "2026-06-22" in out
    assert "sent" in out
    assert "Update from the team" in out


# ============================================================
# 7. cmd_doctor exit codes
# ============================================================


def test_cmd_doctor_returns_zero_when_no_errors(monkeypatch, capsys):
    from insightpulse import cli
    from insightpulse import doctor as doc

    def fake_run_doctor(config):
        return {
            "env": {"name": "env", "status": "ok", "message": "ok"},
            "llm": {"name": "llm", "status": "ok", "message": "ok"},
            "summary": {"ok": 2, "warning": 0, "error": 0, "skipped": 0},
        }

    monkeypatch.setattr(doc, "run_doctor", fake_run_doctor)
    ok = cli.cmd_doctor(as_json=False)
    assert ok is True
    out = capsys.readouterr().out
    assert "[OK]" in out
    assert "error=0" in out


# ============================================================
# 8. cmd_version
# ============================================================


def test_cmd_version_prints_version(capsys):
    from insightpulse import cli
    from insightpulse.version import __version__

    cli.cmd_version()
    out = capsys.readouterr().out
    assert f"insightpulse {__version__}" in out


# ============================================================
# 9. cmd_status
# ============================================================


def test_cmd_status_prints_summary(capsys, monkeypatch, tmp_path):
    """cmd_status prints LLM + last run + health + next steps."""
    from insightpulse import cli, state

    db = tmp_path / "state.db"
    monkeypatch.setenv("INSIGHTPULSE_STATE_PATH", str(db))
    state.init_db(path=db)
    state.upsert_run(
        "2026-06-22",
        started_at="2026-06-22T10:00:00",
        completed_at="2026-06-22T10:05:00",
        subject="Update from the team — week of Jun 22",
        email_status="sent",
    )

    ok = cli.cmd_status()
    assert ok is True
    out = capsys.readouterr().out
    assert "InsightPulse" in out
    assert "Last run" in out
    assert "2026-06-22" in out
    assert "Health check" in out
    assert "Next steps" in out


def test_cmd_status_json_output(capsys, monkeypatch, tmp_path):
    """--json produces machine-readable output."""
    from insightpulse import cli

    db = tmp_path / "state.db"
    monkeypatch.setenv("INSIGHTPULSE_STATE_PATH", str(db))

    ok = cli.cmd_status(as_json=True)
    assert ok is True
    out = capsys.readouterr().out
    parsed = json.loads(out)
    assert "version" in parsed
    assert "api_token_configured" in parsed


# ============================================================
# 10. _looks_unconfigured + main() smart default
# ============================================================


def test_looks_unconfigured_returns_true_without_env(tmp_path, monkeypatch):
    from insightpulse import cli

    monkeypatch.chdir(tmp_path)  # No .env here
    monkeypatch.delenv("LLM_PROVIDER", raising=False)
    assert cli._looks_unconfigured() is True


def test_looks_unconfigured_returns_false_with_env_var(monkeypatch):
    from insightpulse import cli

    monkeypatch.setenv("LLM_PROVIDER", "groq")
    assert cli._looks_unconfigured() is False


def test_looks_unconfigured_returns_false_with_env_file(tmp_path, monkeypatch):
    from insightpulse import cli

    env = tmp_path / ".env"
    env.write_text("LLM_PROVIDER=groq\n")
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("LLM_PROVIDER", raising=False)
    assert cli._looks_unconfigured() is False


def test_main_with_no_args_shows_onboarding_when_unconfigured(tmp_path, monkeypatch, capsys):
    """`insightpulse` with no args + no .env → shows the welcome banner."""
    from insightpulse import cli

    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("LLM_PROVIDER", raising=False)
    monkeypatch.delenv("INSIGHTPULSE_API_TOKEN", raising=False)
    rc = cli.main([])
    assert rc == 0
    out = capsys.readouterr().out
    assert "Welcome to InsightPulse" in out
    assert "insightpulse init" in out


def test_main_with_no_args_shows_status_when_configured(tmp_path, monkeypatch, capsys):
    """`insightpulse` with no args + LLM_PROVIDER set → shows status."""
    from insightpulse import cli

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("LLM_PROVIDER", "groq")
    rc = cli.main([])
    assert rc == 0
    out = capsys.readouterr().out
    # Status was called
    assert "Health check" in out


# ============================================================
# 11. Auto-token on api import (no env var)
# ============================================================


def test_api_auto_generates_token_when_env_missing(monkeypatch):
    """If INSIGHTPULSE_API_TOKEN is unset, the API module auto-generates one
    instead of crashing. Tested in a subprocess to avoid polluting the test
    process's state (api.py reads env at import time)."""
    import subprocess
    import sys as _sys

    # Build a clean env: no INSIGHTPULSE_API_TOKEN, no LLM keys, INSIGHTPULSE_SKIP_DOTENV
    clean_env = {
        "PATH": os.environ.get("PATH", ""),
        "HOME": os.environ.get("HOME", ""),
        "USER": os.environ.get("USER", ""),
        "PYTHONPATH": "/Users/suhaas/Documents/Developer/InsightPulse",
        "INSIGHTPULSE_SKIP_DOTENV": "1",
        "LLM_PROVIDER": "groq",
        "GROQ_API_KEY": "fake",
    }
    clean_env = {k: v for k, v in clean_env.items() if v}

    code = (
        "import sys; sys.path.insert(0, '/Users/suhaas/Documents/Developer/InsightPulse');"
        "import insightpulse.api as api;"
        "print('TOKEN_LEN=' + str(len(api._API_TOKEN)));"
        "print('BANNER_OK=' + ('FIRST-RUN' in (sys.stderr.read() if False else '')))"
    )
    # Just check we can import without RuntimeError
    code = (
        "import sys; sys.path.insert(0, '/Users/suhaas/Documents/Developer/InsightPulse');"
        "import insightpulse.api as api;"
        "assert api._API_TOKEN is not None, 'no token';"
        "assert len(api._API_TOKEN) >= 16, 'token too short';"
        "print('OK')"
    )
    result = subprocess.run(
        [_sys.executable, "-c", code],
        capture_output=True,
        text=True,
        timeout=10,
        env=clean_env,
    )
    assert result.returncode == 0, (
        f"subprocess failed: stdout={result.stdout!r} stderr={result.stderr!r}"
    )
    assert "OK" in result.stdout


# ============================================================
# 12. cmd_demo
# ============================================================


def test_cmd_demo_prints_sample_email(capsys):
    """`insightpulse demo` shows a realistic sample email with no setup."""
    from insightpulse.demo import cmd_demo

    rc = cmd_demo(record=False)
    assert rc == 0
    out = capsys.readouterr().out
    assert "InsightPulse" in out
    assert "demo" in out.lower()
    assert "No API keys" in out
    # Source counts visible
    assert "Linear" in out
    assert "GitHub" in out
    assert "Notion" in out
    # Sample email rendered
    assert "What shipped" in out
    assert "What's at risk" in out
    assert "What's next" in out
    assert "ENG-142" in out  # sample Linear issue
    # Next steps point to init/status/doctor
    assert "insightpulse init" in out


def test_cmd_demo_record_saves_to_state(capsys, monkeypatch, tmp_path):
    """`insightpulse demo --record` saves the demo run to the state store."""
    from insightpulse import state
    from insightpulse.demo import cmd_demo

    db = tmp_path / "state.db"
    monkeypatch.setenv("INSIGHTPULSE_STATE_PATH", str(db))

    rc = cmd_demo(record=True)
    assert rc == 0
    out = capsys.readouterr().out
    assert "Recorded to state store" in out

    # Verify it was actually written
    run = state.get_run("demo")
    assert run is not None
    assert "Update from the team" in run["subject"]
    assert run["email_status"] == "demo"


def test_main_routes_demo_subcommand(capsys, monkeypatch):
    """`insightpulse demo` dispatches to cmd_demo."""
    from insightpulse import cli

    called = []

    def fake_cmd_demo(record: bool = False):
        called.append(record)
        return 0

    monkeypatch.setattr("insightpulse.demo.cmd_demo", fake_cmd_demo, raising=True)

    rc = cli.main(["demo"])
    assert rc == 0
    assert called == [False]

    rc = cli.main(["demo", "--record"])
    assert rc == 0
    assert called == [False, True]


def test_main_unconfigured_suggests_demo(tmp_path, monkeypatch, capsys):
    """When unconfigured, the no-args nudge suggests `insightpulse demo`."""
    from insightpulse import cli

    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("LLM_PROVIDER", raising=False)
    monkeypatch.delenv("INSIGHTPULSE_API_TOKEN", raising=False)
    rc = cli.main([])
    assert rc == 0
    out = capsys.readouterr().out
    assert "Welcome to InsightPulse" in out
    assert "insightpulse demo" in out


# ============================================================
# ICP scoring signals
# ============================================================


def _yhat_row(**overrides):
    """Build a minimal yhat-format lead row as a pandas Series."""
    pd = pytest.importorskip("pandas")
    base = {
        "attended_webinar": 0,
        "registered_for_webinar": 0,
        "completed_form": 0,
        "visited_pricing": 0,
        "acquisition_channel": "Organic Search",
        "company_size": "1-10",
        "industry": "Furniture",
    }
    base.update(overrides)
    return pd.Series(base)


def test_industry_high_value_reads_industry_not_company_size():
    """Regression: the signal used to compare company_size against industry names,
    so it never fired. It must key off the `industry` column."""
    from insightpulse.cli import compute_icp_score

    hv_score, hv_signals = compute_icp_score(_yhat_row(industry="Financial Services"))
    lv_score, lv_signals = compute_icp_score(_yhat_row(industry="Furniture"))

    assert hv_signals["industry_high_value"] is True
    assert lv_signals["industry_high_value"] is False
    assert hv_score > lv_score


def test_industry_high_value_not_triggered_by_company_size():
    """A company_size value must never satisfy the industry signal."""
    from insightpulse.cli import compute_icp_score

    _, signals = compute_icp_score(_yhat_row(company_size="251-1000", industry="Transportation"))
    assert signals["industry_high_value"] is False
    assert signals["company_size_mid_large"] is True


def test_company_size_mid_large_uses_ordering():
    from insightpulse.cli import compute_icp_score

    _, small = compute_icp_score(_yhat_row(company_size="11-50"))
    _, large = compute_icp_score(_yhat_row(company_size="10001+"))
    assert small["company_size_mid_large"] is False
    assert large["company_size_mid_large"] is True
