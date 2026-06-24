"""
InsightPulse — Doctor

Pre-flight health checks for the pipeline. Each check returns a small dict so
the CLI can pretty-print results and the API can render them as JSON.

Check statuses
--------------
- ``"ok"``      — fully working
- ``"warning"`` — usable but suboptimal
- ``"error"``   — broken, will likely fail
- ``"skipped"`` — not configured, intentionally bypassed
"""

from __future__ import annotations

import json
import logging
import os
from typing import Any

import requests

from insightpulse.config import Config, load_config

logger = logging.getLogger(__name__)

# Per-source request timeouts (seconds). LLM pings get longer because they
# hit cold-start inference.
_LLM_TIMEOUT = 15
_HTTP_TIMEOUT = 5

# Static endpoint catalogue. Keeping it module-level so tests can patch the
# callables that use them without having to touch request URLs.
_LINEAR_URL = "https://api.linear.app/graphql"
_GITHUB_URL = "https://api.github.com/user"
_NOTION_URL = "https://api.notion.com/v1/users/me"
_SLACK_URL = "https://slack.com/api/auth.test"
_RESEND_URL = "https://api.resend.com/domains?limit=1"
_NOTION_VERSION = "2022-06-28"

# Provider → (base url, model name, env var holding the key)
_LLM_PROVIDERS: dict[str, tuple[str, str, str]] = {
    "fireworks": (
        "https://api.fireworks.ai/inference/v1/chat/completions",
        "accounts/fireworks/models/llama-v3p1-8b-instruct",
        "FIREWORKS_API_KEY",
    ),
    "groq": (
        "https://api.groq.com/openai/v1/chat/completions",
        "llama-3.1-8b-instant",
        "GROQ_API_KEY",
    ),
    "mistral": (
        "https://api.mistral.ai/v1/chat/completions",
        "mistral-small-latest",
        "MISTRAL_API_KEY",
    ),
}


# ============================================================
# Helpers
# ============================================================


def _result(
    name: str,
    status: str,
    message: str,
    data: dict | None = None,
) -> dict:
    """Build a CheckResult dict."""
    out: dict[str, Any] = {
        "name": name,
        "status": status,
        "message": message,
    }
    if data:
        out["data"] = data
    return out


def _skipped(name: str, message: str) -> dict:
    return _result(name, "skipped", message)


def _ok(name: str, message: str, data: dict | None = None) -> dict:
    return _result(name, "ok", message, data)


def _error(name: str, message: str, data: dict | None = None) -> dict:
    return _result(name, "error", message, data)


def _warning(name: str, message: str, data: dict | None = None) -> dict:
    return _result(name, "warning", message, data)


# ============================================================
# Individual checks
# ============================================================


def check_env(config: Config) -> dict:
    """Verify that ``LLM_PROVIDER`` is set to a known value."""
    provider = (config.llm_provider or "").strip().lower()
    if not provider:
        return _error(
            "env",
            "LLM_PROVIDER is not set. Set it in .env (e.g. LLM_PROVIDER=fireworks).",
        )
    if provider not in _LLM_PROVIDERS:
        return _error(
            "env",
            f"LLM_PROVIDER={provider!r} is not recognised. "
            f"Choose from: {', '.join(sorted(_LLM_PROVIDERS))}.",
        )
    return _ok(
        "env",
        f"LLM_PROVIDER={provider}",
        {"provider": provider, "model": config.llm_model},
    )


def check_llm(config: Config) -> dict:
    """Make a tiny chat completion call to verify the LLM provider works."""
    provider = (config.llm_provider or "").strip().lower()
    if provider not in _LLM_PROVIDERS:
        return _skipped(
            "llm",
            f"LLM_PROVIDER={provider!r} is not configured — skipping LLM ping.",
        )

    url, model, key_env = _LLM_PROVIDERS[provider]
    api_key = os.getenv(key_env)
    if not api_key:
        return _skipped(
            "llm",
            f"{key_env} is not set — skipping LLM ping. "
            f"Add it to .env to enable the {provider} provider.",
        )

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": model,
        "messages": [{"role": "user", "content": "ping"}],
        "temperature": 0,
        "max_tokens": 5,
    }

    try:
        resp = requests.post(url, headers=headers, json=payload, timeout=_LLM_TIMEOUT)
    except requests.Timeout:
        return _error("llm", f"LLM call timed out after {_LLM_TIMEOUT}s.")
    except requests.RequestException as exc:
        return _error("llm", f"LLM call failed: {exc}")

    if resp.status_code >= 400:
        # Trim response body to a useful but bounded size for the message
        snippet = (resp.text or "")[:200]
        return _error(
            "llm",
            f"LLM call returned HTTP {resp.status_code}: {snippet}",
        )

    try:
        body = resp.json()
        content = body["choices"][0]["message"]["content"]
    except (ValueError, KeyError, IndexError) as exc:
        return _error("llm", f"LLM response was not in the expected shape: {exc}")

    return _ok(
        "llm",
        f"LLM reachable via {provider} (model={model}).",
        {"provider": provider, "model": model, "response": str(content)[:80]},
    )


def check_linear(config: Config) -> dict:
    """POST a tiny GraphQL query to verify the Linear API key works."""
    api_key = config.linear.api_key
    if not api_key:
        return _skipped("linear", "LINEAR_API_KEY not set — skipping Linear check.")

    headers = {"Authorization": api_key, "Content-Type": "application/json"}
    payload = {"query": "{ viewer { id name } }"}
    try:
        resp = requests.post(_LINEAR_URL, headers=headers, json=payload, timeout=_HTTP_TIMEOUT)
    except requests.Timeout:
        return _error("linear", "Linear API timed out after 5s.")
    except requests.RequestException as exc:
        return _error("linear", f"Linear API request failed: {exc}")

    if resp.status_code == 401 or resp.status_code == 403:
        return _error(
            "linear",
            f"Linear API returned HTTP {resp.status_code} — check LINEAR_API_KEY.",
        )
    if resp.status_code >= 400:
        return _error("linear", f"Linear API returned HTTP {resp.status_code}.")

    try:
        body = resp.json()
    except ValueError:
        return _error("linear", "Linear API response was not valid JSON.")

    if "errors" in body and body["errors"]:
        return _error("linear", f"Linear API returned errors: {body['errors']}")

    viewer = (body.get("data") or {}).get("viewer") or {}
    name = viewer.get("name", "unknown")
    return _ok("linear", f"Linear OK (viewer: {name}).", {"viewer": viewer})


def check_github() -> dict:
    """GET /user to verify the GITHUB_TOKEN is valid."""
    token = os.getenv("GITHUB_TOKEN")
    if not token:
        return _skipped("github", "GITHUB_TOKEN not set — skipping GitHub check.")

    headers = {"Authorization": f"token {token}", "Accept": "application/vnd.github.v3+json"}
    try:
        resp = requests.get(_GITHUB_URL, headers=headers, timeout=_HTTP_TIMEOUT)
    except requests.Timeout:
        return _error("github", "GitHub API timed out after 5s.")
    except requests.RequestException as exc:
        return _error("github", f"GitHub API request failed: {exc}")

    if resp.status_code == 401:
        return _error("github", "GitHub returned HTTP 401 — check GITHUB_TOKEN.")
    if resp.status_code >= 400:
        return _error("github", f"GitHub returned HTTP {resp.status_code}.")

    try:
        body = resp.json()
    except ValueError:
        return _error("github", "GitHub response was not valid JSON.")

    login = body.get("login", "unknown")
    return _ok("github", f"GitHub OK (user: {login}).", {"login": login})


def check_notion(config: Config) -> dict:
    """GET /users/me to verify the Notion integration is wired up."""
    api_key = config.notion.api_key
    if not api_key:
        return _skipped("notion", "NOTION_API_KEY not set — skipping Notion check.")

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Notion-Version": _NOTION_VERSION,
    }
    try:
        resp = requests.get(_NOTION_URL, headers=headers, timeout=_HTTP_TIMEOUT)
    except requests.Timeout:
        return _error("notion", "Notion API timed out after 5s.")
    except requests.RequestException as exc:
        return _error("notion", f"Notion API request failed: {exc}")

    if resp.status_code == 401:
        return _error("notion", "Notion returned HTTP 401 — check NOTION_API_KEY.")
    if resp.status_code >= 400:
        return _error("notion", f"Notion returned HTTP {resp.status_code}.")

    try:
        body = resp.json()
    except ValueError:
        return _error("notion", "Notion response was not valid JSON.")

    name = (body.get("name") or "unknown").strip() or "unknown"
    bot = body.get("bot") or {}
    owner = bot.get("owner") if isinstance(bot, dict) else None
    workspace = (owner or {}).get("workspace_name") if isinstance(owner, dict) else None
    return _ok(
        "notion",
        f"Notion OK (integration: {name}).",
        {"name": name, "workspace": workspace},
    )


def check_stripe(config: Config) -> dict:
    """Try ``stripe.Account.retrieve()`` to verify the Stripe key."""
    api_key = config.stripe.api_key
    if not api_key:
        return _skipped("stripe", "STRIPE_API_KEY not set — skipping Stripe check.")

    try:
        import stripe  # type: ignore
    except ImportError:
        return _skipped(
            "stripe",
            "stripe package not installed. Run `pip install stripe` to enable Stripe.",
        )

    try:
        stripe.api_key = api_key
        account = stripe.Account.retrieve(timeout=_HTTP_TIMEOUT)
    except Exception as exc:
        # Don't leak the key in the message; show only the class + status hint
        return _error("stripe", f"Stripe Account.retrieve failed: {exc}")

    account_id = getattr(account, "id", None) or "unknown"
    return _ok("stripe", f"Stripe OK (account: {account_id}).", {"id": account_id})


def check_slack(config: Config) -> dict:
    """GET /auth.test to verify the Slack bot token."""
    bot_token = config.slack.api_key
    if not bot_token:
        return _skipped("slack", "SLACK_BOT_TOKEN not set — skipping Slack check.")

    headers = {"Authorization": f"Bearer {bot_token}"}
    try:
        resp = requests.get(_SLACK_URL, headers=headers, timeout=_HTTP_TIMEOUT)
    except requests.Timeout:
        return _error("slack", "Slack API timed out after 5s.")
    except requests.RequestException as exc:
        return _error("slack", f"Slack API request failed: {exc}")

    if resp.status_code >= 400:
        return _error("slack", f"Slack returned HTTP {resp.status_code}.")

    try:
        body = resp.json()
    except ValueError:
        return _error("slack", "Slack response was not valid JSON.")

    if not body.get("ok"):
        err = body.get("error", "unknown_error")
        return _error("slack", f"Slack auth.test returned ok=false ({err}).")

    team = body.get("team", "unknown")
    user = body.get("user", "unknown")
    return _ok("slack", f"Slack OK (team: {team}, user: {user}).", {"team": team, "user": user})


def check_resend() -> dict:
    """GET /domains?limit=1 to verify the Resend API key."""
    api_key = os.getenv("RESEND_API_KEY")
    if not api_key:
        return _skipped("resend", "RESEND_API_KEY not set — skipping Resend check.")

    headers = {"Authorization": f"Bearer {api_key}"}
    try:
        resp = requests.get(_RESEND_URL, headers=headers, timeout=_HTTP_TIMEOUT)
    except requests.Timeout:
        return _error("resend", "Resend API timed out after 5s.")
    except requests.RequestException as exc:
        return _error("resend", f"Resend API request failed: {exc}")

    if resp.status_code == 401:
        return _error("resend", "Resend returned HTTP 401 — check RESEND_API_KEY.")
    if resp.status_code >= 400:
        return _error("resend", f"Resend returned HTTP {resp.status_code}.")

    try:
        body = resp.json()
    except ValueError:
        return _error("resend", "Resend response was not valid JSON.")

    domains = body.get("data") if isinstance(body, dict) else None
    count = len(domains) if isinstance(domains, list) else 0
    return _ok("resend", f"Resend OK ({count} domain(s)).", {"count": count})


def check_email() -> dict:
    """Verify the email pipeline has a working transport.

    Accepts either:
      - Resend:  RESEND_API_KEY + EMAIL_FROM + EMAIL_RECIPIENTS
      - Gmail:   GMAIL_FROM + GMAIL_APP_PASSWORD + EMAIL_RECIPIENTS
    """
    resend_key = os.getenv("RESEND_API_KEY")
    resend_from = os.getenv("EMAIL_FROM")
    gmail_from = os.getenv("GMAIL_FROM")
    gmail_pw = os.getenv("GMAIL_APP_PASSWORD")
    recipients_raw = os.getenv("EMAIL_RECIPIENTS") or ""
    recipients = [r.strip() for r in recipients_raw.split(",") if r.strip()]

    resend_ready = bool(resend_key and resend_from and recipients)
    gmail_ready = bool(gmail_from and gmail_pw and recipients)

    if resend_ready:
        return _ok(
            "email",
            f"Email ready (Resend to {len(recipients)} recipient(s)).",
            {"transport": "resend", "recipients": len(recipients)},
        )
    if gmail_ready:
        return _ok(
            "email",
            f"Email ready (Gmail SMTP to {len(recipients)} recipient(s)).",
            {"transport": "gmail", "recipients": len(recipients)},
        )

    missing: list[str] = []
    if not recipients:
        missing.append("EMAIL_RECIPIENTS")
    if not (resend_key and resend_from):
        # Only flag the Resend bits if Gmail isn't fully configured either
        if not (gmail_from and gmail_pw):
            if not resend_key:
                missing.append("RESEND_API_KEY")
            if not resend_from:
                missing.append("EMAIL_FROM")
            if not gmail_from:
                missing.append("GMAIL_FROM")
            if not gmail_pw:
                missing.append("GMAIL_APP_PASSWORD")
        else:
            missing.append("EMAIL_RECIPIENTS")
    return _error(
        "email",
        f"Email transport not configured. Missing/incomplete: {', '.join(missing)}.",
    )


# ============================================================
# Top-level orchestrator
# ============================================================


def run_doctor(config: Config | None = None) -> dict:
    """Run every health check and return a single report dict.

    The top-level shape is::

        {
            "env":    {...},
            "llm":    {...},
            "linear": {...},
            "github": {...},
            "notion": {...},
            "stripe": {...},
            "slack":  {...},
            "resend": {...},
            "email":  {...},
            "summary": {"ok": N, "warning": N, "error": N, "skipped": N},
        }
    """
    if config is None:
        config = load_config()

    results: dict[str, dict] = {
        "env": check_env(config),
        "llm": check_llm(config),
        "linear": check_linear(config),
        "github": check_github(),
        "notion": check_notion(config),
        "stripe": check_stripe(config),
        "slack": check_slack(config),
        "resend": check_resend(),
        "email": check_email(),
    }

    summary = {"ok": 0, "warning": 0, "error": 0, "skipped": 0}
    for r in results.values():
        status = r.get("status", "error")
        if status in summary:
            summary[status] += 1
        else:
            # Unknown status — count as warning so it surfaces
            summary["warning"] += 1

    return {**results, "summary": summary}


# ============================================================
# CLI formatter
# ============================================================

_STATUS_MARKER = {
    "ok": "[OK]",
    "warning": "[WARN]",
    "error": "[ERR]",
    "skipped": "[skip]",
}


def format_doctor_results(results: dict) -> str:
    """Pretty-print a doctor report for the CLI.

    One line per check, ASCII status markers, then a summary block.
    """
    lines: list[str] = []
    lines.append("InsightPulse doctor")
    lines.append("=" * 60)

    for key, result in results.items():
        if key == "summary":
            continue
        if not isinstance(result, dict):
            continue
        status = result.get("status", "error")
        marker = _STATUS_MARKER.get(status, f"[{status}]")
        name = result.get("name", key)
        message = result.get("message", "")
        lines.append(f"{marker:<7} {name:<8} {message}")

    lines.append("-" * 60)
    summary = results.get("summary", {})
    lines.append(
        "Summary: "
        f"ok={summary.get('ok', 0)} "
        f"warning={summary.get('warning', 0)} "
        f"error={summary.get('error', 0)} "
        f"skipped={summary.get('skipped', 0)}"
    )
    return "\n".join(lines)


# ============================================================
# CLI entry point
# ============================================================

if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="InsightPulse doctor — pre-flight health checks")
    parser.add_argument("--json", action="store_true", help="Print raw JSON instead of pretty text")
    args = parser.parse_args()

    logging.basicConfig(level=logging.WARNING, format="%(levelname)s: %(message)s")

    report = run_doctor()
    if args.json:
        print(json.dumps(report, indent=2, default=str))
    else:
        print(format_doctor_results(report))

    # Exit non-zero on any error
    if report.get("summary", {}).get("error", 0) > 0:
        raise SystemExit(1)
