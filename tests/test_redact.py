"""Tests for the secret / PII redaction utilities."""

from __future__ import annotations

import pytest

from insightpulse import redact

# ============================================================
# redact_secrets — known-format replacements
# ============================================================


def test_redact_secrets_replaces_stripe_live_key():
    text = "Paid via Stripe with key sk_live_abc123XYZdef456GHIjkl789."
    out = redact.redact_secrets(text)
    assert "sk_live_abc123XYZdef456GHIjkl789" not in out
    assert "[REDACTED]" in out


def test_redact_secrets_replaces_stripe_test_key():
    text = "Test payment: sk_test_4eC39HqLyjWDarjtT1zdp7dc"
    out = redact.redact_secrets(text)
    assert "sk_test_4eC39HqLyjWDarjtT1zdp7dc" not in out


def test_redact_secrets_replaces_openai_key():
    text = "OPENAI_API_KEY=sk-proj-abcdefghijklmnopqrstuvwxyz1234567890ABCD"
    out = redact.redact_secrets(text)
    assert "sk-proj-" not in out


def test_redact_secrets_replaces_github_pat():
    text = "Token: ghp_abc123XYZdef456GHIjkl789MNO012pqr"
    out = redact.redact_secrets(text)
    assert "ghp_abc123" not in out


def test_redact_secrets_replaces_notion_keys():
    text = "Use ntn_V4cN7p9qZ0aBcDeFgHiJkLmNoPqRsTuVwXyZ12345 to access"
    out = redact.redact_secrets(text)
    assert "ntn_V4cN7p9qZ0aBcDeFgHiJkLmNoPqRsTuVwXyZ12345" not in out
    # And the legacy "secret_" prefix
    text2 = "secret_aBcDeFgHiJkLmNoPqRsTuVwXyZ1234567890"
    out2 = redact.redact_secrets(text2)
    assert "secret_aBcDeFgHiJkLmNoPqRsTuVwXyZ1234567890" not in out2


def test_redact_secrets_replaces_resend_key():
    text = "RESEND_API_KEY=re_abc123XYZdef456GHI"
    out = redact.redact_secrets(text)
    assert "re_abc123XYZdef456GHI" not in out


def test_redact_secrets_replaces_fireworks_key():
    text = "FW key: fw_abc123XYZdef456GHI789"
    out = redact.redact_secrets(text)
    assert "fw_abc123" not in out


def test_redact_secrets_replaces_groq_key():
    text = "Using gsk_abc123XYZdef456GHIjklMNO for inference"
    out = redact.redact_secrets(text)
    assert "gsk_abc123" not in out


def test_redact_secrets_replaces_bearer_token():
    text = "Authorization: Bearer abc123XYZdef456GHIjklMNO789pqr"
    out = redact.redact_secrets(text)
    assert "Bearer abc123" not in out
    assert "[REDACTED]" in out


def test_redact_secrets_replaces_jwt():
    text = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJ1c2VyMSJ9.SflKxwRJSMeKKF2QT4fwpMeJf36POk6yJV_adQssw5c"
    out = redact.redact_secrets(text)
    assert "eyJhbGciOiJI" not in out


def test_redact_secrets_replaces_pem_block():
    text = (
        "Private key follows:\n"
        "-----BEGIN RSA PRIVATE KEY-----\n"
        "MIIEpAIBAAKCAQEA...lots of base64...abcdefghijklmnop\n"
        "-----END RSA PRIVATE KEY-----\n"
        "End of block"
    )
    out = redact.redact_secrets(text)
    assert "BEGIN RSA PRIVATE KEY" not in out
    assert "End of block" in out  # surrounding text untouched


def test_redact_secrets_passes_through_clean_text():
    text = "Shipped the rewrite on Tuesday. Closed 12 issues this week."
    assert redact.redact_secrets(text) == text


# ============================================================
# redact_title
# ============================================================


def test_redact_title_short_passthrough():
    assert redact.redact_title("Untitled") == "Untitled"
    assert redact.redact_title("") == ""
    assert redact.redact_title(None or "") == ""  # type: ignore[arg-type]


def test_redact_title_long_truncates_with_ellipsis():
    long_title = "Week of June 18, 2026 — Q2 retrospective notes"
    out = redact.redact_title(long_title, max_visible=8)
    assert out == "Week of …"


def test_redact_title_fully_redacts_if_contains_secret():
    title = "Maton Api Key = 7TMcK6bxowbWNmFOt6rfi0dD46kbWnfr8EEg1sM3fLs5zR5PoiBC9h0wDnXKqjLLySm5c70_oyII-Kbfd8KWtgxctHU_Dotky0Y"
    out = redact.redact_title(title)
    # The key shape is captured by looks_like_secret — title is fully redacted
    assert "7TMcK6" not in out
    assert out == "[REDACTED]"


# ============================================================
# looks_like_secret
# ============================================================


@pytest.mark.parametrize(
    "text",
    [
        "Maton Api Key = 7TMcK6bxowbWNmFOt6rfi0dD46kbWnfr8EEg1sM3fLs5zR5PoiBC9h0wDnXKqjLLySm5c70_oyII-Kbfd8KWtgxctHU_Dotky0Y",
        "sk_live_4eC39HqLyjWDarjtT1zdp7dc",
        "Bearer abc123XYZdef456GHIjklMNO789pqr",
        "AKIAIOSFODNN7EXAMPLE",
        "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJ1c2VyMSJ9.abcdefghij",
        "-----BEGIN RSA PRIVATE KEY-----\nstuff\n-----END RSA PRIVATE KEY-----",
    ],
)
def test_looks_like_secret_detects_each_pattern(text):
    assert redact.looks_like_secret(text) is True


@pytest.mark.parametrize(
    "text",
    [
        "Shipped the rewrite",
        "Q2 retrospective notes",
        "OTP for the team retreat",
        "2FA migration plan",
        "Week of June 18, 2026",
        "https://app.notion.com/p/389dfb08b109819084e8ec5c11d736a7",
    ],
)
def test_looks_like_secret_passes_through_clean_text(text):
    assert redact.looks_like_secret(text) is False


def test_looks_like_secret_empty():
    assert redact.looks_like_secret("") is False


def test_redact_secrets_idempotent():
    """Calling redact twice yields the same output."""
    text = "Token: ghp_abc123XYZdef456GHIjklMNO012pqr"
    once = redact.redact_secrets(text)
    twice = redact.redact_secrets(once)
    assert once == twice


def test_redact_secrets_custom_placeholder():
    text = "sk_test_4eC39HqLyjWDarjtT1zdp7dc"
    out = redact.redact_secrets(text, placeholder="***")
    assert "***" in out
    assert "[REDACTED]" not in out


def test_redact_secrets_preserves_text_around_secrets():
    text = "Use the key sk_test_4eC39HqLyjWDarjtT1zdp7dc to authenticate"
    out = redact.redact_secrets(text)
    assert out.startswith("Use the key ")
    assert out.endswith(" to authenticate")
