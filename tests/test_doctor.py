"""Tests for InsightPulse doctor / health checks."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import requests

from insightpulse import doctor


def _make_config(**overrides):
    """Build a Config with safe defaults — no real API keys required."""
    from insightpulse.config import Config, SourceConfig

    config = Config(
        llm_provider="groq",
        llm_model="llama-3.1-8b-instant",
        linear=SourceConfig(enabled=True, api_key=None),
        github=SourceConfig(enabled=False, api_key=None),
        notion=SourceConfig(enabled=True, api_key=None),
        stripe=SourceConfig(enabled=False, api_key=None),
        slack=SourceConfig(enabled=False, api_key=None),
    )
    for k, v in overrides.items():
        setattr(config, k, v)
    return config


def _resp(status=200, json_data=None, text=""):
    """Build a fake requests.Response."""
    r = MagicMock(spec=requests.Response)
    r.status_code = status
    r.ok = 200 <= status < 400
    r.text = text or (json_data and "") or ""
    if json_data is not None:
        r.json.return_value = json_data
    else:
        # .json() should raise if called on a non-JSON body
        r.json.side_effect = ValueError("no json")
    return r


# ============================================================
# LLM
# ============================================================


def test_check_llm_groq_ok(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "gsk_test_key")
    config = _make_config(llm_provider="groq")

    fake = _resp(200, {"choices": [{"message": {"content": "pong"}}]})
    with patch("insightpulse.doctor.requests.post", return_value=fake) as mock_post:
        result = doctor.check_llm(config)

    assert result["status"] == "ok"
    assert "groq" in result["message"]
    assert result["data"]["provider"] == "groq"
    # The model should be the cheap ping model
    assert result["data"]["model"] == "llama-3.1-8b-instant"
    # Verify we actually called the right endpoint
    called_url = mock_post.call_args.args[0]
    assert "groq.com" in called_url


def test_check_llm_groq_error(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "gsk_test_key")
    config = _make_config(llm_provider="groq")

    with patch(
        "insightpulse.doctor.requests.post",
        side_effect=requests.ConnectionError("boom"),
    ):
        result = doctor.check_llm(config)

    assert result["status"] == "error"
    assert "boom" in result["message"] or "ConnectionError" in result["message"]


def test_check_llm_skipped_no_key(monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.delenv("FIREWORKS_API_KEY", raising=False)
    monkeypatch.delenv("MISTRAL_API_KEY", raising=False)
    config = _make_config(llm_provider="groq")

    result = doctor.check_llm(config)
    assert result["status"] == "skipped"
    assert "GROQ_API_KEY" in result["message"]


# ============================================================
# Notion
# ============================================================


def test_check_notion_ok(monkeypatch):
    monkeypatch.setenv("NOTION_API_KEY", "secret_test_key")
    config = _make_config(notion__api_key="secret_test_key")
    # SourceConfig needs the api_key set on it directly
    from insightpulse.config import SourceConfig

    config.notion = SourceConfig(enabled=True, api_key="secret_test_key")

    fake = _resp(
        200,
        {
            "object": "user",
            "id": "user-1",
            "name": "InsightPulse Test",
            "bot": {"owner": {"workspace_name": "Acme Co"}},
        },
    )
    with patch("insightpulse.doctor.requests.get", return_value=fake) as mock_get:
        result = doctor.check_notion(config)

    assert result["status"] == "ok"
    assert "InsightPulse Test" in result["message"]
    called_url = mock_get.call_args.args[0]
    assert "/users/me" in called_url


def test_check_notion_unauthorized(monkeypatch):
    config = _make_config()
    from insightpulse.config import SourceConfig

    config.notion = SourceConfig(enabled=True, api_key="bad_key")

    fake = _resp(401, {"code": "unauthorized", "message": "API key invalid"})
    with patch("insightpulse.doctor.requests.get", return_value=fake):
        result = doctor.check_notion(config)

    assert result["status"] == "error"
    assert "401" in result["message"]


# ============================================================
# Resend
# ============================================================


def test_check_resend_ok(monkeypatch):
    monkeypatch.setenv("RESEND_API_KEY", "re_test_key")

    fake = _resp(200, {"object": "list", "data": [{"id": "dom-1", "name": "example.com"}]})
    with patch("insightpulse.doctor.requests.get", return_value=fake) as mock_get:
        result = doctor.check_resend()

    assert result["status"] == "ok"
    assert "1 domain" in result["message"]
    called_url = mock_get.call_args.args[0]
    assert "api.resend.com/domains" in called_url


# ============================================================
# Email
# ============================================================


def test_check_email_ok(monkeypatch):
    monkeypatch.setenv("RESEND_API_KEY", "re_test_key")
    monkeypatch.setenv("EMAIL_FROM", "team@example.com")
    monkeypatch.setenv("EMAIL_RECIPIENTS", "a@x.com,b@x.com")
    monkeypatch.delenv("GMAIL_FROM", raising=False)
    monkeypatch.delenv("GMAIL_APP_PASSWORD", raising=False)

    result = doctor.check_email()
    assert result["status"] == "ok"
    assert result["data"]["transport"] == "resend"
    assert result["data"]["recipients"] == 2


def test_check_email_error(monkeypatch):
    monkeypatch.delenv("RESEND_API_KEY", raising=False)
    monkeypatch.delenv("EMAIL_FROM", raising=False)
    monkeypatch.delenv("EMAIL_RECIPIENTS", raising=False)
    monkeypatch.delenv("GMAIL_FROM", raising=False)
    monkeypatch.delenv("GMAIL_APP_PASSWORD", raising=False)

    result = doctor.check_email()
    assert result["status"] == "error"
    # All three transport flags should appear in the message
    msg = result["message"]
    assert any(token in msg for token in ["RESEND", "GMAIL", "EMAIL_RECIPIENTS"])


# ============================================================
# run_doctor + formatter
# ============================================================


def test_run_doctor_returns_summary(monkeypatch):
    monkeypatch.setenv("RESEND_API_KEY", "re_test")
    monkeypatch.setenv("EMAIL_FROM", "team@example.com")
    monkeypatch.setenv("EMAIL_RECIPIENTS", "a@x.com")
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.delenv("FIREWORKS_API_KEY", raising=False)
    monkeypatch.delenv("MISTRAL_API_KEY", raising=False)

    config = _make_config(llm_provider="groq")

    # Patch the individual check functions so we don't hit the network
    fake_results = {
        "env": {"name": "env", "status": "ok", "message": "ok"},
        "llm": {"name": "llm", "status": "skipped", "message": "no key"},
        "linear": {"name": "linear", "status": "skipped", "message": "no key"},
        "github": {"name": "github", "status": "skipped", "message": "no token"},
        "notion": {"name": "notion", "status": "ok", "message": "ok"},
        "stripe": {"name": "stripe", "status": "skipped", "message": "no key"},
        "slack": {"name": "slack", "status": "skipped", "message": "no token"},
        "resend": {"name": "resend", "status": "ok", "message": "ok"},
        "email": {"name": "email", "status": "ok", "message": "ok"},
    }
    with patch.multiple(
        "insightpulse.doctor",
        check_env=lambda c: fake_results["env"],
        check_llm=lambda c: fake_results["llm"],
        check_linear=lambda c: fake_results["linear"],
        check_github=lambda: fake_results["github"],
        check_notion=lambda c: fake_results["notion"],
        check_stripe=lambda c: fake_results["stripe"],
        check_slack=lambda c: fake_results["slack"],
        check_resend=lambda: fake_results["resend"],
        check_email=lambda: fake_results["email"],
    ):
        report = doctor.run_doctor(config=config)

    # All 9 checks present
    for key in ("env", "llm", "linear", "github", "notion", "stripe", "slack", "resend", "email"):
        assert key in report

    # Summary has the right shape
    summary = report["summary"]
    assert set(summary.keys()) == {"ok", "warning", "error", "skipped"}
    # We constructed 4 ok + 5 skipped
    assert summary["ok"] == 4
    assert summary["skipped"] == 5
    assert summary["error"] == 0
    assert summary["warning"] == 0


def test_format_doctor_results():
    results = {
        "env": {"name": "env", "status": "ok", "message": "LLM_PROVIDER=groq"},
        "llm": {"name": "llm", "status": "skipped", "message": "no key"},
        "linear": {"name": "linear", "status": "error", "message": "401"},
        "email": {"name": "email", "status": "ok", "message": "Resend ready"},
        "summary": {"ok": 2, "warning": 0, "error": 1, "skipped": 1},
    }

    out = doctor.format_doctor_results(results)

    # Header
    assert "InsightPulse doctor" in out
    # Status markers
    assert "[OK]" in out
    assert "[skip]" in out
    assert "[ERR]" in out
    # Individual lines
    assert "env" in out
    assert "LLM_PROVIDER=groq" in out
    # Summary footer
    assert "ok=2" in out
    assert "error=1" in out
    assert "skipped=1" in out
