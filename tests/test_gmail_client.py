"""Tests for the gmail_client — Resend + Gmail SMTP send paths."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest
import requests

# ============================================================
# Helpers
# ============================================================


def _resp(status=200, json_data=None, text=""):
    """Build a fake ``requests.Response`` for the Resend path."""
    r = MagicMock(spec=requests.Response)
    r.status_code = status
    r.ok = 200 <= status < 400
    r.text = text or ""
    if json_data is not None:
        r.json.return_value = json_data
    else:
        r.json.side_effect = ValueError("no json")
    return r


@pytest.fixture
def resend_env(monkeypatch):
    """Configure a Resend transport and one recipient."""
    monkeypatch.setenv("RESEND_API_KEY", "re_test_key")
    monkeypatch.setenv("EMAIL_FROM", "team@example.com")
    monkeypatch.setenv("EMAIL_RECIPIENTS", "a@x.com,b@x.com")
    # Make sure no Gmail config is set, so the test isolates the Resend path
    monkeypatch.delenv("GMAIL_FROM", raising=False)
    monkeypatch.delenv("GMAIL_APP_PASSWORD", raising=False)


@pytest.fixture
def gmail_env(monkeypatch):
    """Configure a Gmail SMTP transport and one recipient."""
    monkeypatch.delenv("RESEND_API_KEY", raising=False)
    monkeypatch.delenv("EMAIL_FROM", raising=False)
    monkeypatch.setenv("GMAIL_FROM", "me@gmail.com")
    monkeypatch.setenv("GMAIL_APP_PASSWORD", "abcd efgh ijkl mnop")
    monkeypatch.setenv("EMAIL_RECIPIENTS", "a@x.com")


# ============================================================
# 1. Resend path is used when RESEND_API_KEY is set
# ============================================================


def test_send_email_routes_to_resend_when_key_set(resend_env):
    from insightpulse import gmail_client

    fake = _resp(200, {"id": "msg-123"})
    with patch("insightpulse.gmail_client.requests.post", return_value=fake) as mock_post:
        ok = gmail_client.send_email(
            subject="Test",
            body="Hello",
        )

    assert ok is True
    # The Resend endpoint was called twice (once per recipient)
    assert mock_post.call_count == 2
    # Every call hit the Resend endpoint
    for call in mock_post.call_args_list:
        assert call.args[0] == "https://api.resend.com/emails"
        headers = call.kwargs["headers"]
        assert headers["Authorization"] == "Bearer re_test_key"
    # The two recipients were iterated
    seen_to = [c.kwargs["json"]["to"] for c in mock_post.call_args_list]
    assert seen_to == [["a@x.com"], ["b@x.com"]]
    # The from / subject / text are the same for all calls
    first_payload = mock_post.call_args_list[0].kwargs["json"]
    assert first_payload["from"] == "team@example.com"
    assert first_payload["subject"] == "Test"
    assert first_payload["text"] == "Hello"


# ============================================================
# 2. Gmail SMTP path is used when only Gmail is configured
# ============================================================


def test_send_email_falls_back_to_gmail_smtp(gmail_env):
    from insightpulse import gmail_client

    fake_server = MagicMock()
    fake_server.__enter__ = MagicMock(return_value=fake_server)
    fake_server.__exit__ = MagicMock(return_value=False)

    with patch("smtplib.SMTP_SSL", return_value=fake_server) as mock_smtp:
        ok = gmail_client.send_email(subject="Test", body="Hello")

    assert ok is True
    mock_smtp.assert_called_once_with("smtp.gmail.com", 465)
    fake_server.login.assert_called_once_with("me@gmail.com", "abcd efgh ijkl mnop")
    fake_server.sendmail.assert_called_once()
    # sendmail is called with the From, To list, and the rendered message
    args = fake_server.sendmail.call_args.args
    assert args[0] == "me@gmail.com"
    assert args[1] == ["a@x.com"]


# ============================================================
# 3. No transport configured → returns False
# ============================================================


def test_send_email_returns_false_when_no_transport(monkeypatch):
    from insightpulse import gmail_client

    monkeypatch.delenv("RESEND_API_KEY", raising=False)
    monkeypatch.delenv("EMAIL_FROM", raising=False)
    monkeypatch.delenv("GMAIL_FROM", raising=False)
    monkeypatch.delenv("GMAIL_APP_PASSWORD", raising=False)
    monkeypatch.delenv("EMAIL_RECIPIENTS", raising=False)

    ok = gmail_client.send_email(subject="Test", body="Hello")
    assert ok is False


# ============================================================
# 4. Resend returns False on first-recipient error
# ============================================================


def test_send_via_resend_returns_false_on_first_recipient_error(resend_env):
    from insightpulse import gmail_client

    # First recipient succeeds, second fails. Should return False (per
    # current semantics: fail fast on any error).
    fake_responses = [
        _resp(200, {"id": "msg-1"}),
        _resp(500, text="internal error"),
    ]

    with patch("insightpulse.gmail_client.requests.post", side_effect=fake_responses):
        ok = gmail_client.send_email(subject="Test", body="Hello")

    assert ok is False
