"""
InsightPulse — LLM Synthesizer

Supports Fireworks AI, Mistral, and Groq via provider routing.
"""
from __future__ import annotations

import json
import logging
import sys
from pathlib import Path

import requests

from insightpulse.config import load_config
from insightpulse.models import AggregatedData, SynthesizedUpdate
from insightpulse.prompts import FALLBACK_PROMPT, RISK_EXTRACTION_PROMPT, SYNTHESIS_PROMPT

logger = logging.getLogger(__name__)

# ----- Provider endpoints -----
FIREWORKS_BASE = "https://api.fireworks.ai/inference/v1"
MISTRAL_BASE = "https://api.mistral.ai/v1"
GROQ_BASE = "https://api.groq.com/openai/v1"


# ----- Fireworks -----
def _call_fireworks(
    messages: list[dict],
    model: str,
    api_key: str,
    temperature: float = 0.7,
    max_tokens: int = 800,
) -> str:
    """Call Fireworks AI chat completion (OpenAI-compatible endpoint)."""
    url = f"{FIREWORKS_BASE}/chat/completions"
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": f"accounts/fireworks/models/{model}",
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
    }
    resp = requests.post(url, headers=headers, json=payload, timeout=30)
    resp.raise_for_status()
    return resp.json()["choices"][0]["message"]["content"]


# ----- Mistral -----
def _call_mistral(
    messages: list[dict],
    model: str,
    api_key: str,
    temperature: float = 0.7,
    max_tokens: int = 800,
) -> str:
    """Call Mistral AI chat completion."""
    url = f"{MISTRAL_BASE}/chat/completions"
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
    resp = requests.post(url, headers=headers, json=payload, timeout=30)
    resp.raise_for_status()
    return resp.json()["choices"][0]["message"]["content"]


# ----- Groq -----
def _call_groq(
    messages: list[dict],
    model: str,
    api_key: str,
    temperature: float = 0.7,
    max_tokens: int = 800,
) -> str:
    """Call Groq chat completion (OpenAI-compatible endpoint)."""
    url = f"{GROQ_BASE}/chat/completions"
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
    resp = requests.post(url, headers=headers, json=payload, timeout=30)
    resp.raise_for_status()
    return resp.json()["choices"][0]["message"]["content"]


def _format_work_data(data: AggregatedData) -> str:
    """Serialize AggregatedData into a human-readable string for the LLM."""
    lines = [
        f"PERIOD: {data.period_start.strftime('%Y-%m-%d')} to {data.period_end.strftime('%Y-%m-%d')}",
        "",
    ]

    for name, metrics in data.sources.items():
        lines.append(f"--- {name.upper()} ---")
        lines.append(f"Completed: {metrics.items_completed} | In Progress: {metrics.items_in_progress} | Blocked: {metrics.items_blocked}")
        if metrics.summary:
            lines.append(f"Summary: {metrics.summary}")

        if metrics.notable_items:
            lines.append("Notable items:")
            for item in metrics.notable_items[:8]:
                assignee_str = f" (@{item.assignee})" if item.assignee else ""
                date_str = f" [{item.completed_at.strftime('%m/%d')}]" if item.completed_at else ""
                labels_str = f" [{', '.join(item.labels[:2])}]" if item.labels else ""
                lines.append(f"  - {item.title} ({item.source}{date_str}{labels_str}{assignee_str})")
                if item.url:
                    lines.append(f"    URL: {item.url}")
        lines.append("")

    return "\n".join(lines)


def synthesize(data: AggregatedData, config=None) -> SynthesizedUpdate:
    """
    Main entry point. Routes to Fireworks, Mistral, or Groq based on config.llm_provider.
    """
    if config is None:
        config = load_config()

    work_data_str = _format_work_data(data)

    # If no real data was collected, use the fallback prompt
    has_real_data = any(
        m.items_completed > 0 or m.items_in_progress > 0
        for m in data.sources.values()
    )

    prompt = SYNTHESIS_PROMPT.format(work_data=work_data_str)
    if not has_real_data:
        prompt = FALLBACK_PROMPT

    messages = [
        {"role": "system", "content": "You are a senior product operations analyst. Write concise, well-structured stakeholder updates."},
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
        logger.error("LLM call failed: %s", exc)
        return SynthesizedUpdate(
            highlights=["[Update pending — data collection in progress]"],
            risks=["No material risks this week."],
            next_week=["[Pending]"],
            raw_email_body="Generation failed. Check data pipeline.",
        )

    update = _parse_synthesis(raw_output, has_real_data)
    return update


def _parse_synthesis(raw: str, has_real_data: bool) -> SynthesizedUpdate:
    """
    Parse LLM output into a SynthesizedUpdate.
    Handles: full 3-section structured output, partial output, or unexpected format.
    """
    highlights: list[str] = []
    risks: list[str] = []
    next_week: list[str] = []

    current_section = "highlights"
    for line in raw.strip().split("\n"):
        line = line.strip()
        if not line or line.startswith("---"):
            continue

        # Section header detection
        upper = line.upper()
        if "HIGHLIGHT" in upper and not upper.startswith("#"):
            current_section = "highlights"
            continue
        elif any(k in upper for k in ["RISK", "BLOCKER", "CONCERN"]) and not upper.startswith("#"):
            current_section = "risks"
            continue
        elif any(k in upper for k in ["NEXT", "COMING", "WEEK AHEAD"]) and not upper.startswith("#"):
            current_section = "next_week"
            continue

        # Content line
        cleaned = line.lstrip("•-*·").strip()
        if not cleaned:
            continue

        if current_section == "highlights":
            highlights.append(cleaned)
        elif current_section == "risks":
            risks.append(cleaned)
        elif current_section == "next_week":
            next_week.append(cleaned)

    # Ensure we have at least something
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


# ============================================================
# CLI
# ============================================================

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")

    # Load data from file (written by data_aggregator.py)
    data_path = Path(__file__).parent.parent / "data" / "aggregated_output.json"

    if not data_path.exists():
        print(f"Run data_aggregator.py first to generate {data_path}")
        sys.exit(1)

    from insightpulse.models import AggregatedData

    raw = json.loads(data_path.read_text())
    data = AggregatedData(
        period_start=config.period_start,
        period_end=config.period_end,
        sources={},  # simplified for CLI
    )

    # Rebuild sources from dict (simplified)
    from insightpulse.data_aggregator import aggregate
    data = aggregate()

    update = synthesize(data)

    subject, body = update.to_email()
    print(f"\n=== GENERATED EMAIL ===")
    print(f"SUBJECT: {subject}\n")
    print(body)


def _parse_dt(val) -> "datetime":
    from datetime import datetime
    if isinstance(val, datetime):
        return val
    return datetime.fromisoformat(str(val).replace("Z", "+00:00"))
