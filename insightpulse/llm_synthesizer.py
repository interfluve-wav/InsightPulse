"""
InsightPulse — LLM Synthesizer

Supports Fireworks AI, Mistral, and Groq via provider routing.
"""

from __future__ import annotations

import json
import logging
import os
import random
import time

import requests

from insightpulse import redact
from insightpulse.config import load_config
from insightpulse.models import AggregatedData, SynthesizedUpdate
from insightpulse.prompts import (
    FALLBACK_PROMPT,
    RISK_EXTRACTION_PROMPT,
    SYNTHESIS_PROMPT,
)

logger = logging.getLogger(__name__)

# ----- Provider endpoints -----
FIREWORKS_BASE = "https://api.fireworks.ai/inference/v1"
MISTRAL_BASE = "https://api.mistral.ai/v1"
GROQ_BASE = "https://api.groq.com/openai/v1"

# ----- Retry / timeout tuning -----
DEFAULT_TIMEOUT = 30
DEFAULT_MAX_ATTEMPTS = 3
# Status codes worth retrying: rate limits and transient upstream failures.
RETRY_STATUS_CODES = frozenset({408, 409, 425, 429, 500, 502, 503, 504})


def _timeout() -> int:
    """Per-request timeout in seconds (``INSIGHTPULSE_LLM_TIMEOUT``)."""
    try:
        return max(1, int(os.getenv("INSIGHTPULSE_LLM_TIMEOUT", "") or DEFAULT_TIMEOUT))
    except ValueError:
        return DEFAULT_TIMEOUT


def _max_attempts() -> int:
    """Total attempts per call, including the first (``INSIGHTPULSE_LLM_MAX_ATTEMPTS``)."""
    try:
        return max(1, int(os.getenv("INSIGHTPULSE_LLM_MAX_ATTEMPTS", "") or DEFAULT_MAX_ATTEMPTS))
    except ValueError:
        return DEFAULT_MAX_ATTEMPTS


def _retry_after_seconds(resp: requests.Response | None) -> float | None:
    """Parse a ``Retry-After`` header (seconds form) if the provider sent one."""
    if resp is None:
        return None
    raw = resp.headers.get("Retry-After") if getattr(resp, "headers", None) else None
    if not raw:
        return None
    try:
        return max(0.0, float(str(raw).strip()))
    except (TypeError, ValueError):
        return None


def _sleep_for_attempt(attempt: int, resp: requests.Response | None) -> None:
    """Sleep before the next attempt: honour Retry-After, else exponential backoff."""
    hinted = _retry_after_seconds(resp)
    if hinted is not None:
        delay = min(hinted, 30.0)
    else:
        # 1s, 2s, 4s ... plus jitter so parallel runs don't sync up.
        delay = min(2.0 ** (attempt - 1), 8.0) + random.uniform(0, 0.25)
    logger.info("Retrying LLM call in %.1fs (attempt %d failed)", delay, attempt)
    time.sleep(delay)


def _post_chat_completion(
    *,
    url: str,
    model: str,
    messages: list[dict],
    api_key: str,
    temperature: float,
    max_tokens: int,
) -> str:
    """POST to an OpenAI-compatible /chat/completions endpoint, with retries.

    Retries on connection/timeout errors and on the status codes in
    :data:`RETRY_STATUS_CODES` using exponential backoff with jitter, honouring a
    ``Retry-After`` header when the provider supplies one. 4xx responses that are
    not rate limits (e.g. 401 bad key, 400 bad request) fail immediately — there
    is nothing to gain from retrying those.

    Raises:
        requests.HTTPError / requests.RequestException: if every attempt fails.
    """
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": model,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
    }

    attempts = _max_attempts()
    timeout = _timeout()
    last_exc: Exception | None = None

    for attempt in range(1, attempts + 1):
        resp = None
        try:
            resp = requests.post(url, headers=headers, json=payload, timeout=timeout)
            resp.raise_for_status()
            return resp.json()["choices"][0]["message"]["content"]
        except requests.HTTPError as exc:
            last_exc = exc
            status = getattr(resp, "status_code", None)
            if status not in RETRY_STATUS_CODES or attempt == attempts:
                raise
            logger.warning("LLM call got HTTP %s (attempt %d/%d)", status, attempt, attempts)
        except (requests.ConnectionError, requests.Timeout) as exc:
            last_exc = exc
            if attempt == attempts:
                raise
            logger.warning("LLM call %s (attempt %d/%d)", type(exc).__name__, attempt, attempts)
        _sleep_for_attempt(attempt, resp)

    # Defensive: the loop either returns or raises, but keep mypy and future
    # refactors honest.
    raise last_exc if last_exc else RuntimeError("LLM call failed with no exception recorded")


# ----- Fireworks -----
def _call_fireworks(
    messages: list[dict],
    model: str,
    api_key: str,
    temperature: float = 0.7,
    max_tokens: int = 800,
) -> str:
    """Call Fireworks AI chat completion (OpenAI-compatible endpoint)."""
    # Fireworks wants the fully-qualified account path; callers pass the bare
    # model name, but tolerate an already-qualified one.
    qualified = model if model.startswith("accounts/") else f"accounts/fireworks/models/{model}"
    return _post_chat_completion(
        url=f"{FIREWORKS_BASE}/chat/completions",
        model=qualified,
        messages=messages,
        api_key=api_key,
        temperature=temperature,
        max_tokens=max_tokens,
    )


# ----- Mistral -----
def _call_mistral(
    messages: list[dict],
    model: str,
    api_key: str,
    temperature: float = 0.7,
    max_tokens: int = 800,
) -> str:
    """Call Mistral AI chat completion."""
    return _post_chat_completion(
        url=f"{MISTRAL_BASE}/chat/completions",
        model=model,
        messages=messages,
        api_key=api_key,
        temperature=temperature,
        max_tokens=max_tokens,
    )


# ----- Groq -----
def _call_groq(
    messages: list[dict],
    model: str,
    api_key: str,
    temperature: float = 0.7,
    max_tokens: int = 800,
) -> str:
    """Call Groq chat completion (OpenAI-compatible endpoint)."""
    return _post_chat_completion(
        url=f"{GROQ_BASE}/chat/completions",
        model=model,
        messages=messages,
        api_key=api_key,
        temperature=temperature,
        max_tokens=max_tokens,
    )


def _format_work_data(data: AggregatedData) -> str:
    """Serialize AggregatedData into a human-readable string for the LLM."""
    lines = [
        f"PERIOD: {data.period_start.strftime('%Y-%m-%d')} to {data.period_end.strftime('%Y-%m-%d')}",
        "",
    ]

    for name, metrics in data.sources.items():
        lines.append(f"--- {name.upper()} ---")
        lines.append(
            f"Completed: {metrics.items_completed} | In Progress: {metrics.items_in_progress} | Blocked: {metrics.items_blocked}"
        )
        if metrics.summary:
            lines.append(f"Summary: {metrics.summary}")

        if metrics.notable_items:
            lines.append("Notable items:")
            for item in metrics.notable_items[:8]:
                assignee_str = f" (@{item.assignee})" if item.assignee else ""
                date_str = f" [{item.completed_at.strftime('%m/%d')}]" if item.completed_at else ""
                labels_str = f" [{', '.join(item.labels[:2])}]" if item.labels else ""
                lines.append(
                    f"  - {item.title} ({item.source}{date_str}{labels_str}{assignee_str})"
                )
                if item.url:
                    lines.append(f"    URL: {item.url}")
        lines.append("")

    return "\n".join(lines)


def _format_extracted_risks(risks: list[dict]) -> str:
    """Render the pre-extracted risk list as a prompt block.

    Returns an empty string if no risks were extracted.
    """
    if not risks:
        return ""
    lines = ["", "PRE-EXTRACTED RISKS (from a dedicated risk-scanning pass):", ""]
    for r in risks:
        title = str(r.get("title", "")).strip()
        desc = str(r.get("risk_description", "")).strip()
        src = str(r.get("source", "")).strip()
        iid = str(r.get("item_id", "")).strip()
        if not title and not desc:
            continue
        prefix = f"[{src} {iid}]" if (src or iid) else ""
        lines.append(f"- {prefix} {title} — {desc}".strip())
    return "\n".join(lines) + "\n" if len(lines) > 3 else ""


# Small models for the risk-extraction pass — fast + cheap
_RISK_MODEL_BY_PROVIDER = {
    "groq": "llama-3.1-8b-instant",
    "fireworks": "accounts/fireworks/models/llama-v3p1-8b-instruct",
    "mistral": "mistral-small-latest",
}


def pre_extract_risks(data: AggregatedData, config=None) -> list[dict]:
    """
    Run a dedicated risk-scanning LLM pass over the aggregated work data.

    Returns a list of dicts: [{item_id, title, source, risk_description}, ...]
    On any error, returns an empty list (the synthesis step continues without it).
    """
    if config is None:
        config = load_config()

    work_data_str = _format_work_data(data)
    prompt = RISK_EXTRACTION_PROMPT.format(work_data=work_data_str)
    messages = [
        {
            "role": "system",
            "content": "You extract risk items from work data and return strict JSON. Never include prose.",
        },
        {"role": "user", "content": prompt},
    ]

    provider = config.llm_provider or "fireworks"
    model = _RISK_MODEL_BY_PROVIDER.get(provider, _RISK_MODEL_BY_PROVIDER["fireworks"])
    temperature = 0.0
    max_tokens = 600

    try:
        if provider == "groq":
            if not config.groq_api_key:
                logger.debug("No GROQ_API_KEY for risk extraction; skipping")
                return []
            raw = _call_groq(messages, model, config.groq_api_key, temperature, max_tokens)
        elif provider == "mistral":
            if not config.mistral_api_key:
                logger.debug("No MISTRAL_API_KEY for risk extraction; skipping")
                return []
            raw = _call_mistral(messages, model, config.mistral_api_key, temperature, max_tokens)
        else:
            if not config.fireworks_api_key:
                logger.debug("No FIREWORKS_API_KEY for risk extraction; skipping")
                return []
            raw = _call_fireworks(
                messages, model, config.fireworks_api_key, temperature, max_tokens
            )
    except Exception as exc:
        logger.warning("Risk pre-extraction call failed: %s", exc)
        return []

    return _parse_risk_extraction(raw)


def _parse_risk_extraction(raw: str) -> list[dict]:
    """Parse the LLM's risk-extraction output. Tolerant of prose around the JSON."""
    if not raw:
        return []
    text = raw.strip()
    # Find the first { and the last }
    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end == -1 or end <= start:
        logger.debug("Risk extraction: no JSON object found in output")
        return []
    candidate = text[start : end + 1]
    try:
        parsed = json.loads(candidate)
    except json.JSONDecodeError as exc:
        logger.debug("Risk extraction: JSON parse failed: %s", exc)
        return []
    if not isinstance(parsed, dict):
        return []
    risks = parsed.get("risks", [])
    if not isinstance(risks, list):
        return []
    cleaned: list[dict] = []
    for r in risks:
        if not isinstance(r, dict):
            continue
        cleaned.append(
            {
                "item_id": str(r.get("item_id", "")).strip(),
                "title": str(r.get("title", "")).strip(),
                "source": str(r.get("source", "")).strip(),
                "risk_description": str(r.get("risk_description", "")).strip(),
            }
        )
    return cleaned


def synthesize(
    data: AggregatedData,
    config=None,
    extracted_risks: list[dict] | None = None,
) -> SynthesizedUpdate:
    """
    Main entry point. Routes to Fireworks, Mistral, or Groq based on config.llm_provider.

    Args:
        data: Aggregated work data from all enabled sources.
        config: Optional Config (loaded from .env if not provided).
        extracted_risks: Optional pre-extracted risk items (from pre_extract_risks).
            When provided, they are appended to the synthesis prompt as additional context.
    """
    if config is None:
        config = load_config()

    work_data_str = _format_work_data(data)

    # If no real data was collected, use the fallback prompt
    has_real_data = any(
        m.items_completed > 0 or m.items_in_progress > 0 for m in data.sources.values()
    )

    # If we have a pre-extracted risk list, format it for the prompt
    extracted_risks_block = _format_extracted_risks(extracted_risks or [])

    prompt = SYNTHESIS_PROMPT.format(
        work_data=work_data_str,
        extracted_risks=extracted_risks_block,
    )
    if not has_real_data:
        prompt = FALLBACK_PROMPT

    messages = [
        {
            "role": "system",
            "content": "You are a senior product operations analyst. Write concise, well-structured stakeholder updates.",
        },
        {"role": "user", "content": prompt},
    ]

    logger.info("Calling LLM provider=%s model=%s", config.llm_provider, config.llm_model)

    try:
        if config.llm_provider == "mistral":
            if not config.mistral_api_key:
                raise ValueError(
                    "MISTRAL_API_KEY not set. Set it in your .env file or switch LLM_PROVIDER to 'fireworks'."
                )
            raw_output = _call_mistral(
                messages=messages,
                model=config.llm_model or "mistral-small-latest",
                api_key=config.mistral_api_key,
                temperature=0.7,
                max_tokens=800,
            )
        elif config.llm_provider == "groq":
            if not config.groq_api_key:
                raise ValueError(
                    "GROQ_API_KEY not set. Set it in your .env file or switch LLM_PROVIDER to 'fireworks'."
                )
            raw_output = _call_groq(
                messages=messages,
                model=config.llm_model or "llama-3.3-70b-versatile",
                api_key=config.groq_api_key,
                temperature=0.7,
                max_tokens=800,
            )
        else:  # fireworks (default)
            if not config.fireworks_api_key:
                raise ValueError(
                    "FIREWORKS_API_KEY not set. Set it in your .env file, or set LLM_PROVIDER=mistral / groq."
                )
            raw_output = _call_fireworks(
                messages=messages,
                model=config.llm_model or "deepseek-v3",
                api_key=config.fireworks_api_key,
                temperature=0.7,
                max_tokens=800,
            )
    except Exception as exc:
        # Some provider errors (e.g. Groq 400s) echo the request body in the
        # exception, which would leak Notion titles / sensitive data. Scrub
        # the message before logging.
        safe_exc = redact.redact_secrets(str(exc))
        logger.error("LLM call failed: %s", safe_exc)
        return SynthesizedUpdate(
            highlights=["[Update pending — data collection in progress]"],
            risks=["No material risks this week."],
            next_week=["[Pending]"],
            raw_email_body="Generation failed. Check data pipeline.",
        )

    update = _parse_synthesis(raw_output, has_real_data)
    # Defence in depth: scrub any secret-shaped strings the LLM echoed back
    # before persisting / sending. The source-side filters should have caught
    # obvious cases; this is a backstop in case a Notion title didn't match
    # the substring filter but still contains a key.
    update = SynthesizedUpdate(
        highlights=[redact.redact_secrets(h) for h in update.highlights],
        risks=[redact.redact_secrets(r) for r in update.risks],
        next_week=[redact.redact_secrets(n) for n in update.next_week],
        raw_email_body=redact.redact_secrets(update.raw_email_body),
    )
    return update


def _parse_synthesis(raw: str, has_real_data: bool) -> SynthesizedUpdate:
    """
    Parse LLM output into a SynthesizedUpdate.
    Handles: full 3-section structured output, partial output, or unexpected format.

    Section headers are detected in both ALL-CAPS ("HIGHLIGHTS") and sentence-case
    ("What shipped", "What's at risk", "What's next"). The opening greeting line
    ("Hi,", "Hey team,") is captured as the first highlight so it survives into
    the email opening.
    """
    highlights: list[str] = []
    risks: list[str] = []
    next_week: list[str] = []

    current_section = "highlights"

    # Sentence-case header patterns (in addition to ALL-CAPS detection below)
    highlights_headers = (
        "what shipped",
        "what we shipped",
        "shipped",
        "highlights",
        "this week",
        "wins",
        "what we did",
    )
    risks_headers = (
        "what's at risk",
        "whats at risk",
        "at risk",
        "risks",
        "blockers",
        "concerns",
        "what's blocking us",
    )
    next_week_headers = (
        "what's next",
        "whats next",
        "next week",
        "up next",
        "coming up",
        "next",
        "looking ahead",
        "week ahead",
    )

    for line in raw.strip().split("\n"):
        line = line.strip()
        if not line or line.startswith("---"):
            continue

        upper = line.upper()
        lowered = line.lower().rstrip(" :—-")

        # ALL-CAPS header detection (back-compat)
        if "HIGHLIGHT" in upper and not upper.startswith("#"):
            current_section = "highlights"
            continue
        if any(k in upper for k in ["RISK", "BLOCKER", "CONCERN"]) and not upper.startswith("#"):
            current_section = "risks"
            continue
        if any(k in upper for k in ["NEXT", "COMING", "WEEK AHEAD"]) and not upper.startswith("#"):
            current_section = "next_week"
            continue

        # Sentence-case header detection — only treat as a header if the line is
        # short (so we don't catch bullets that happen to start with those words).
        if len(line) < 40 and lowered in highlights_headers:
            current_section = "highlights"
            continue
        if len(line) < 40 and lowered in risks_headers:
            current_section = "risks"
            continue
        if len(line) < 40 and lowered in next_week_headers:
            current_section = "next_week"
            continue

        # Skip a bare greeting line — we'll add a real one in the formatter
        if line.lower().rstrip(" ,!.") in (
            "hi",
            "hey",
            "hello",
            "hi there",
            "hey team",
            "hi all",
            "team",
        ):
            continue

        # Content line
        cleaned = line.lstrip("•-*·–—").strip()
        if not cleaned:
            continue

        # Drop bullet content that is literally just the section header again
        if cleaned.lower().rstrip(" :.") in highlights_headers + risks_headers + next_week_headers:
            continue

        if current_section == "highlights":
            highlights.append(cleaned)
        elif current_section == "risks":
            risks.append(cleaned)
        elif current_section == "next_week":
            next_week.append(cleaned)

    # Ensure we have at least something in each section
    if not highlights:
        highlights = ["[No highlights generated — check data sources]"]
    if not risks:
        risks = ["No material risks this week."]
    if not next_week:
        next_week = ["[No items planned — check data sources]"]

    return SynthesizedUpdate(
        highlights=highlights,
        risks=risks,
        next_week=next_week,
        raw_email_body=raw,
    )
