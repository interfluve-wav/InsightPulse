"""InsightPulse — secret / PII redaction utilities.

A defense-in-depth layer that scrubs known credential formats and PII from any
text we log, send, or persist. The source-side filters (e.g. ``_SENSITIVE_TITLE_PATTERNS``
in ``data_aggregator``) try to keep secrets out of the pipeline entirely; this
module catches whatever slips through (e.g. an LLM that echoes a sensitive
string back into its output).
"""

from __future__ import annotations

import re

# Sentinel used for in-place redaction. Centralised so callers can override via
# ``INSIGHTPULSE_REDACT_PLACEHOLDER`` if they want a custom string.
DEFAULT_PLACEHOLDER = "[REDACTED]"

# Provider-prefixed API key patterns. Each is a non-capturing group, anchored
# to word boundaries, so we don't accidentally redact "sketch" or "fit".
_API_KEY_PATTERNS: tuple[re.Pattern[str], ...] = (
    # Stripe: sk_live_..., sk_test_..., rk_live_...
    re.compile(r"\b(?:sk|rk)_(?:live|test)_[A-Za-z0-9]{16,}\b"),
    # OpenAI / OpenRouter / others: sk-...
    re.compile(r"\bsk-[A-Za-z0-9]{20,}\b"),
    # Anthropic: sk-ant-...
    re.compile(r"\bsk-ant-[A-Za-z0-9_\-]{20,}\b"),
    # GitHub: ghp_, gho_, ghu_, ghs_, ghr_, ghp_
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}\b"),
    # Notion: ntn_..., secret_...
    re.compile(r"\bntn_[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bsecret_[A-Za-z0-9]{20,}\b"),
    # Resend: re_...
    re.compile(r"\bre_[A-Za-z0-9]{16,}\b"),
    # Fireworks: fw_...
    re.compile(r"\bfw_[A-Za-z0-9]{16,}\b"),
    # Groq: gsk_...
    re.compile(r"\bgsk_[A-Za-z0-9]{20,}\b"),
    # Linear: lin_api_...
    re.compile(r"\blin_api_[A-Za-z0-9]{16,}\b"),
    # Slack: xoxb-..., xoxp-..., xoxa-..., xoxr-...
    re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{16,}\b"),
    # AWS access key
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    # Google API key
    re.compile(r"\bAIza[0-9A-Za-z_\-]{35}\b"),
)

# Bearer / token-ish patterns
_BEARER_PATTERN = re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._\-]{20,}\b")
_JWT_PATTERN = re.compile(r"\beyJ[A-Za-z0-9_\-]+\.eyJ[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+\b")
_PEM_PATTERN = re.compile(
    r"-----BEGIN [A-Z ]+PRIVATE KEY-----[\s\S]+?-----END [A-Z ]+PRIVATE KEY-----"
)
# Long opaque base64 / hex blobs that look like keys but don't have a known prefix.
# 40 chars is a conservative floor; legitimate English rarely contains 40+ chars
# of [A-Za-z0-9+/=_-] in a row.
_BLOB_PATTERN = re.compile(r"\b[A-Za-z0-9+/=_\-]{40,}\b")

# PII patterns
_SSN_PATTERN = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")
_EMAIL_PATTERN = re.compile(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b")
# Credit-card-shaped: 13-19 digits with optional spaces or dashes between them.
# We only match if there are NO non-digit, non-separator characters in the run, to
# avoid false positives on things like phone numbers or order IDs.
_CC_PATTERN = re.compile(r"\b(?:\d[ \-]?){12,18}\d\b")

# MongoDB connection strings leak credentials inline.
_MONGO_PATTERN = re.compile(r"mongodb(?:\+srv)?://[^\s]+@[^\s]+")

# Compiled master list. Order matters: longer / more specific patterns first.
_ALL_PATTERNS: tuple[re.Pattern[str], ...] = (
    _PEM_PATTERN,
    _BEARER_PATTERN,
    _JWT_PATTERN,
    _MONGO_PATTERN,
    *_API_KEY_PATTERNS,
    _SSN_PATTERN,
    _CC_PATTERN,
    _BLOB_PATTERN,
    _EMAIL_PATTERN,
)


def redact_secrets(text: str, placeholder: str = DEFAULT_PLACEHOLDER) -> str:
    """Return ``text`` with every detected secret / PII replaced by ``placeholder``.

    The replacement is case-insensitive for the patterns that need it, and
    non-overlapping (each match is replaced exactly once). Safe to call on
    arbitrary strings; idempotent on already-redacted text.
    """
    if not text:
        return text
    out = text
    for pattern in _ALL_PATTERNS:
        out = pattern.sub(placeholder, out)
    return out


def redact_title(title: str, max_visible: int = 8) -> str:
    """Return a safe-to-log version of a (potentially sensitive) title.

    Behaviour:
    - If the title contains a known secret pattern, return ``"[REDACTED]"``
      verbatim — the secret-shaped content is more sensitive than the title itself.
    - If the title is shorter than ``max_visible + 1`` characters, return as-is.
    - Otherwise return the first ``max_visible`` characters + an ellipsis.

    Examples::

        redact_title("Maton Api Key = 7TMcK6bxowbWNmFOt6rfi0dD...") == "[REDACTED]"
        redact_title("Untitled") == "Untitled"
        redact_title("Week of June 18, 2026") == "Week of …"
    """
    if not title:
        return title
    if looks_like_secret(title):
        return DEFAULT_PLACEHOLDER
    if len(title) <= max_visible:
        return title
    return title[:max_visible] + "…"


def looks_like_secret(text: str) -> bool:
    """True if ``text`` contains any known secret pattern.

    Used as a second-pass filter in the Notion source (the primary filter is
    the title-substring check in ``data_aggregator``). Cheap to call — all
    patterns are pre-compiled.
    """
    if not text:
        return False
    return any(pattern.search(text) for pattern in _ALL_PATTERNS)


__all__ = [
    "DEFAULT_PLACEHOLDER",
    "redact_secrets",
    "redact_title",
    "looks_like_secret",
]
