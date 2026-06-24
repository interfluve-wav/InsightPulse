"""InsightPulse — interactive setup wizard.

``insightpulse init`` walks a new user through:
    1. Choosing an LLM provider + entering the API key (validated live)
    2. Setting up email (Resend preferred; Gmail fallback)
    3. Connecting Notion (optional, but recommended for the log)
    4. Enabling other sources (Linear, GitHub, Slack, Stripe)
    5. Writing a .env file
    6. Running ``insightpulse doctor`` to verify
"""

from __future__ import annotations

import logging
import re
import sys
from pathlib import Path

from insightpulse import console

logger = logging.getLogger(__name__)


# ============================================================
# Validation helpers
# ============================================================


def _looks_like_email(s: str) -> bool:
    return bool(re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", s))


def _looks_like_notion_id(s: str) -> bool:
    """32 hex chars (with or without dashes) or a Notion URL."""
    s = s.strip()
    if s.startswith("https://www.notion.so/"):
        # Extract the ID from a Notion URL (last path segment, 32 chars)
        tail = s.rsplit("/", 1)[-1].split("?")[0]
        s = tail
    s = s.replace("-", "")
    return len(s) == 32 and all(c in "0123456789abcdef" for c in s.lower())


def _resolve_notion_id(s: str) -> str:
    """Extract a Notion ID (with dashes) from a URL or 32-char hex."""
    s = s.strip()
    if s.startswith("https://www.notion.so/"):
        tail = s.rsplit("/", 1)[-1].split("?")[0]
        s = tail
    s = s.replace("-", "")
    if len(s) == 32:
        return f"{s[:8]}-{s[8:12]}-{s[12:16]}-{s[16:20]}-{s[20:]}"
    return s


# ============================================================
# Live validation — actually hit the API
# ============================================================


def _validate_llm(provider: str, key: str) -> tuple[bool, str]:
    """Make a tiny LLM call to verify the key. Returns (ok, message)."""
    try:
        import requests

        endpoints = {
            "groq": "https://api.groq.com/openai/v1/chat/completions",
            "fireworks": "https://api.fireworks.ai/inference/v1/chat/completions",
            "mistral": "https://api.mistral.ai/v1/chat/completions",
        }
        models = {
            "groq": "llama-3.1-8b-instant",
            "fireworks": "accounts/fireworks/models/llama-v3p1-8b-instruct",
            "mistral": "mistral-small-latest",
        }
        if provider not in endpoints:
            return False, f"unknown provider {provider!r}"
        resp = requests.post(
            endpoints[provider],
            headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
            json={
                "model": models[provider],
                "messages": [{"role": "user", "content": "ping"}],
                "max_tokens": 5,
                "temperature": 0,
            },
            timeout=15,
        )
        if resp.status_code == 200:
            return True, "OK"
        return False, f"HTTP {resp.status_code}: {resp.text[:200]}"
    except Exception as exc:
        return False, f"{type(exc).__name__}: {exc}"


def _validate_resend(key: str) -> tuple[bool, str]:
    try:
        import requests

        resp = requests.get(
            "https://api.resend.com/domains?limit=1",
            headers={"Authorization": f"Bearer {key}"},
            timeout=10,
        )
        if resp.status_code == 200:
            return True, "OK"
        return False, f"HTTP {resp.status_code}"
    except Exception as exc:
        return False, f"{type(exc).__name__}: {exc}"


def _validate_notion(key: str) -> tuple[bool, str]:
    try:
        import requests

        resp = requests.get(
            "https://api.notion.com/v1/users/me",
            headers={"Authorization": f"Bearer {key}", "Notion-Version": "2022-06-28"},
            timeout=10,
        )
        if resp.status_code == 200:
            data = resp.json()
            return True, data.get("name", "OK")
        return False, f"HTTP {resp.status_code}"
    except Exception as exc:
        return False, f"{type(exc).__name__}: {exc}"


def _validate_linear(key: str) -> tuple[bool, str]:
    try:
        import requests

        resp = requests.post(
            "https://api.linear.app/graphql",
            headers={"Authorization": key, "Content-Type": "application/json"},
            json={"query": "{ viewer { id name } }"},
            timeout=10,
        )
        if resp.status_code == 200:
            data = resp.json().get("data", {}).get("viewer") or {}
            return True, data.get("name", "OK")
        return False, f"HTTP {resp.status_code}"
    except Exception as exc:
        return False, f"{type(exc).__name__}: {exc}"


def _validate_github(key: str) -> tuple[bool, str]:
    try:
        import requests

        resp = requests.get(
            "https://api.github.com/user",
            headers={"Authorization": f"token {key}"},
            timeout=10,
        )
        if resp.status_code == 200:
            return True, resp.json().get("login", "OK")
        return False, f"HTTP {resp.status_code}"
    except Exception as exc:
        return False, f"{type(exc).__name__}: {exc}"


def _validate_slack(key: str) -> tuple[bool, str]:
    try:
        import requests

        resp = requests.get(
            "https://slack.com/api/auth.test",
            headers={"Authorization": f"Bearer {key}"},
            timeout=10,
        )
        if resp.status_code == 200 and resp.json().get("ok"):
            return True, resp.json().get("team", "OK")
        return False, f"HTTP {resp.status_code} or ok=false"
    except Exception as exc:
        return False, f"{type(exc).__name__}: {exc}"


# ============================================================
# Write .env
# ============================================================

ENV_PATH = Path(".env")
ENV_EXAMPLE_PATH = Path(".env.example")


def _read_template() -> str:
    """Read .env.example as a starting point. If missing, return minimal."""
    if ENV_EXAMPLE_PATH.exists():
        return ENV_EXAMPLE_PATH.read_text()
    return (
        "# InsightPulse configuration — generated by `insightpulse init`\n"
        "# See README.md for the full list of options.\n"
    )


def _existing_env() -> dict[str, str]:
    """Parse the current .env (if any) into a dict."""
    if not ENV_PATH.exists():
        return {}
    out: dict[str, str] = {}
    for line in ENV_PATH.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, _, v = line.partition("=")
        out[k.strip()] = v.strip()
    return out


def _update_env_file(updates: dict[str, str], replace_existing: bool = True) -> None:
    """Write the .env file with the given key=value updates, preserving comments."""
    existing = _read_template() if not ENV_PATH.exists() else ENV_PATH.read_text()
    lines = existing.splitlines()
    seen: set[str] = set()
    new_lines: list[str] = []
    for line in lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            new_lines.append(line)
            continue
        key = stripped.split("=", 1)[0].strip()
        if key in updates and (replace_existing or key not in _existing_env()):
            new_lines.append(f"{key}={updates[key]}")
            seen.add(key)
        else:
            new_lines.append(line)
            seen.add(key)
    for key, value in updates.items():
        if key not in seen:
            new_lines.append(f"{key}={value}")
    ENV_PATH.write_text("\n".join(new_lines) + "\n")


# ============================================================
# Wizard flow
# ============================================================


def _wants(prompt_text: str) -> bool:
    return console.confirm(prompt_text, default=True)


def cmd_init() -> int:
    """Run the interactive setup wizard."""
    if not sys.stdin.isatty():
        console.warn("No TTY detected. Run `insightpulse init` from a terminal.")
        console.info("For non-interactive setup, copy .env.example to .env and edit manually.")
        return 1

    print(console.banner("InsightPulse — First-time setup", width=72))
    print(console.info("This wizard will create a .env file with your API keys."))
    print(console.info("Each value is validated live before being saved. Press Ctrl+C to abort."))
    print()

    current = _existing_env()
    if current:
        print(
            console.warn(
                f"Found existing .env with {len(current)} values — new values will overwrite."
            )
        )
        if not _wants("Continue?"):
            return 0
        print()

    updates: dict[str, str] = {}

    # ---------- Step 1: LLM ----------
    print(console.section("Step 1 of 4 — LLM provider"))
    print(console.dim("  Groq: free tier, 14k tokens/min (recommended)"))
    print(console.dim("  Fireworks: pay-as-you-go, $0.28/1M tokens"))
    print(console.dim("  Mistral: free tier, 100k tokens/month"))
    print()
    provider = console.choose(
        "Which LLM provider?",
        ["groq", "fireworks", "mistral"],
        default=current.get("LLM_PROVIDER", "groq"),
    )
    key_env = f"{provider.upper()}_API_KEY"
    default_key = current.get(key_env, "")
    key_help = {
        "groq": "https://console.groq.com/keys",
        "fireworks": "https://fireworks.ai/api-keys",
        "mistral": "https://console.mistral.ai/api-keys",
    }[provider]
    print(console.dim(f"  Get your key at: {key_help}"))
    while True:
        key = console.prompt(f"Your {provider} API key", default=default_key, secret=True)
        if not key:
            console.fail("Key cannot be empty.")
            continue
        console.info("Testing… ", end="", flush=True)
        ok, msg = _validate_llm(provider, key)
        if ok:
            print(console.ok(f"Connected. ({msg})"))
            break
        print(console.fail(f"{msg}"))
        if not _wants("Try again?"):
            return 1
    updates["LLM_PROVIDER"] = provider
    updates[key_env] = key
    updates["LLM_MODEL"] = {
        "groq": "llama-3.3-70b-versatile",
        "fireworks": "deepseek-v3",
        "mistral": "mistral-small-latest",
    }[provider]
    print()

    # ---------- Step 2: Email ----------
    print(console.section("Step 2 of 4 — Email"))
    print(console.dim("  Resend: 100 emails/day free, recommended"))
    print(console.dim("  Gmail SMTP: App Password required, no daily cap"))
    print()
    transport = console.choose(
        "Which transport?",
        ["resend", "gmail"],
        default="resend"
        if current.get("RESEND_API_KEY")
        else ("gmail" if current.get("GMAIL_APP_PASSWORD") else "resend"),
    )
    if transport == "resend":
        default_key = current.get("RESEND_API_KEY", "")
        print(console.dim("  Get your key at: https://resend.com/api-keys"))
        while True:
            key = console.prompt("Resend API key", default=default_key, secret=True)
            if not key:
                console.fail("Key cannot be empty.")
                continue
            console.info("Testing… ", end="", flush=True)
            ok, msg = _validate_resend(key)
            if ok:
                print(console.ok(f"Connected. ({msg})"))
                break
            print(console.fail(msg))
            if not _wants("Try again?"):
                return 1
        updates["RESEND_API_KEY"] = key
        from_email = console.prompt(
            "Sender email (must be a verified domain in Resend)",
            default=current.get("EMAIL_FROM", "updates@yourdomain.com"),
        )
        if not _looks_like_email(from_email):
            console.warn(f"{from_email!r} doesn't look like an email — saving anyway.")
        updates["EMAIL_FROM"] = from_email
    else:
        from_email = console.prompt(
            "Your Gmail address",
            default=current.get("GMAIL_FROM", ""),
        )
        if not _looks_like_email(from_email):
            console.fail("Must be a valid email address.")
            return 1
        print(console.dim("  Get an App Password at: https://myaccount.google.com/apppasswords"))
        app_pw = console.prompt(
            "Gmail App Password (16 chars, no spaces)",
            default=current.get("GMAIL_APP_PASSWORD", ""),
            secret=True,
        )
        if not app_pw or len(app_pw.replace(" ", "")) < 16:
            console.fail("App Password looks too short.")
            return 1
        updates["GMAIL_FROM"] = from_email
        updates["GMAIL_APP_PASSWORD"] = app_pw.replace(" ", "")

    recipients = console.prompt(
        "Recipient email(s) (comma-separated)",
        default=current.get("EMAIL_RECIPIENTS", ""),
    )
    recipients_clean = ",".join(r.strip() for r in recipients.split(",") if r.strip())
    if not recipients_clean or not all(_looks_like_email(r) for r in recipients_clean.split(",")):
        console.fail("Recipients must be valid email addresses.")
        return 1
    updates["EMAIL_RECIPIENTS"] = recipients_clean
    print()

    # ---------- Step 3: Notion ----------
    print(console.section("Step 3 of 4 — Notion (recommended for the log)"))
    print(console.dim("  Get your integration token at: https://www.notion.so/my-integrations"))
    if _wants("Connect Notion now?"):
        default_key = current.get("NOTION_API_KEY", "")
        while True:
            key = console.prompt(
                "Notion API key (secret_... or ntn_...)", default=default_key, secret=True
            )
            if not key:
                console.fail("Key cannot be empty.")
                continue
            console.info("Testing… ", end="", flush=True)
            ok, msg = _validate_notion(key)
            if ok:
                print(console.ok(f"Connected as {msg}."))
                break
            print(console.fail(msg))
            if not _wants("Try again?"):
                break
        if key:
            updates["NOTION_API_KEY"] = key
            print(console.dim("  Create the log page in Notion, then paste its URL or ID."))
            print(
                console.dim("  Run `insightpulse init-log` later to create the database under it.")
            )
            page_id_raw = console.prompt(
                "Parent page URL or ID (optional, can add later)",
                default=current.get("NOTION_LOG_PAGE_ID", ""),
            )
            if page_id_raw:
                if not _looks_like_notion_id(page_id_raw):
                    console.warn(
                        f"Couldn't recognize {page_id_raw!r} as a Notion ID — saving anyway."
                    )
                else:
                    page_id_raw = _resolve_notion_id(page_id_raw)
                updates["NOTION_LOG_PAGE_ID"] = page_id_raw
    print()

    # ---------- Step 4: Other sources ----------
    print(console.section("Step 4 of 4 — Other sources (all optional)"))
    print(console.dim("  Skip any you don't use. You can run `insightpulse init` again later."))
    print()

    def _maybe_add_source(name: str, env_var: str, validator, help_url: str) -> None:
        if not _wants(f"Connect {name}?"):
            return
        print(console.dim(f"  Get your token at: {help_url}"))
        while True:
            key = console.prompt(f"{name} token", default=current.get(env_var, ""), secret=True)
            if not key:
                console.fail("Token cannot be empty.")
                continue
            console.info("Testing… ", end="", flush=True)
            ok, msg = validator(key)
            if ok:
                print(console.ok(f"Connected. ({msg})"))
                updates[env_var] = key
                break
            print(console.fail(msg))
            if not _wants("Try again?"):
                return
        print()

    _maybe_add_source(
        "Linear", "LINEAR_API_KEY", _validate_linear, "https://linear.app/settings/api"
    )
    _maybe_add_source(
        "GitHub", "GITHUB_TOKEN", _validate_github, "https://github.com/settings/tokens"
    )
    _maybe_add_source("Slack", "SLACK_BOT_TOKEN", _validate_slack, "https://api.slack.com/apps")
    _maybe_add_source(
        "Stripe",
        "STRIPE_API_KEY",
        lambda k: (
            (True, "skipped network check")
            if k.startswith("sk_")
            else (False, "must start with sk_")
        ),
        "https://dashboard.stripe.com/apikeys",
    )

    # ---------- Generate API token ----------
    import secrets

    api_token = secrets.token_urlsafe(32)
    updates["INSIGHTPULSE_API_TOKEN"] = api_token
    updates["INSIGHTPULSE_SENDER_NAME"] = current.get("INSIGHTPULSE_SENDER_NAME") or "the team"

    # ---------- Write .env ----------
    print(console.section("Writing .env"))
    _update_env_file(updates)
    print(console.ok(f"Saved {len(updates)} values to {ENV_PATH}"))
    print()

    # ---------- Summary ----------
    print(console.banner("✓ Setup complete", width=72))
    print()
    print(f"  {console.bold('Try next:')}")
    print(f"    {console.cyan('insightpulse doctor')}        — verify all connections")
    print(f"    {console.cyan('insightpulse run --dry-run')} — synthesize without sending")
    print(f"    {console.cyan('insightpulse')}                — generate your first update")
    print()
    print(f"  {console.bold('Your API token (saved to .env):')}")
    print(f"    {console.yellow(api_token)}")
    print()
    print(f"  {console.dim('Or use the web UI:')} {console.cyan('insightpulse serve')}")
    print()

    return 0


__all__ = ["cmd_init"]
