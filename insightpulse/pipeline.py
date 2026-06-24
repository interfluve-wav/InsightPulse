"""InsightPulse — pipeline runner.

The single source of truth for the full pipeline:

    aggregate data → optional risk pre-extract → synthesize via LLM
    → scrub LLM output → send email → log to Notion → record state.

Both ``cli.cmd_run`` and ``api.run_pipeline_sync`` delegate here so the two
entry points can't drift apart. New entry points (webhooks, schedulers, etc.)
should also call ``run_pipeline``.
"""

from __future__ import annotations

import logging
import os
from typing import Any

logger = logging.getLogger(__name__)


# ============================================================
# Feature flags
# ============================================================


def _risk_extraction_enabled() -> bool:
    val = os.getenv("INSIGHTPULSE_RISK_EXTRACTION", "false").strip().lower()
    return val in ("1", "true", "yes", "on")


def _state_available() -> bool:
    try:
        from insightpulse import state  # noqa: F401

        return True
    except ImportError:
        return False


# ============================================================
# Public entry point
# ============================================================


def run_pipeline(
    *,
    dry_run: bool = False,
    live_test: bool = False,
    greeting: str | None = None,
    sign_off: str | None = None,
    sender_name: str | None = None,
    period_start: str | None = None,
    period_end: str | None = None,
) -> dict[str, Any]:
    """Run the full InsightPulse pipeline.

    Returns a dict with all run details (the same shape ``api.run_pipeline_sync``
    used to return). The dict is also written to the state store if available.

    The function never raises on pipeline failure — it records a state row with
    ``email_status="failed"`` and surfaces the error in the returned dict's
    ``error`` key. Callers can branch on ``result["email_status"]``.
    """
    # Deferred imports so the module is importable without dotenv / API keys.
    from insightpulse.config import load_config
    from insightpulse.data_aggregator import aggregate
    from insightpulse.gmail_client import send_email
    from insightpulse.llm_synthesizer import pre_extract_risks, synthesize
    from insightpulse.notion_logger import log_to_notion

    config = load_config()
    if period_start is not None:
        from datetime import datetime

        config.period_start = datetime.fromisoformat(period_start.replace("Z", "+00:00"))
    if period_end is not None:
        from datetime import datetime

        config.period_end = datetime.fromisoformat(period_end.replace("Z", "+00:00"))

    period_key = config.period_start.strftime("%Y-%m-%d")

    # Step 1: aggregate data
    data = aggregate(config)
    source_names = list(data.sources.keys())

    if not source_names:
        return {
            "period_key": period_key,
            "sources": [],
            "email_status": "skipped",
            "log_page_id": None,
            "log_url": None,
            "subject": "",
            "body": "",
            "highlights": [],
            "risks": [],
            "next_week": [],
            "email_sent": False,
            "live_test": live_test,
            "dry_run": dry_run,
            "error": "no data sources enabled",
        }

    # Step 1.5: optional risk pre-extraction
    extracted_risks: list[dict] = []
    if _risk_extraction_enabled():
        try:
            extracted_risks = pre_extract_risks(data, config=config)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Risk pre-extraction failed: %s", type(exc).__name__)

    # Step 2: state mark_started
    if _state_available():
        try:
            from insightpulse import state as _state

            _state.init_db()
            _state.mark_started(period_key, config.llm_provider, config.llm_model)
        except Exception as exc:  # noqa: BLE001
            logger.debug("state.mark_started failed: %s", type(exc).__name__)

    # Step 3: synthesize
    try:
        update = synthesize(data, config=config, extracted_risks=extracted_risks)
        subject, body = update.to_email(
            greeting=greeting, sign_off=sign_off, sender_name=sender_name
        )
    except Exception as exc:  # noqa: BLE001
        logger.exception("Pipeline synthesize step failed for period_key=%s", period_key)
        _record_failure(
            period_key=period_key,
            sources=source_names,
            llm_provider=config.llm_provider,
            llm_model=config.llm_model,
            exc=exc,
        )
        return {
            "period_key": period_key,
            "sources": source_names,
            "email_status": "failed",
            "log_page_id": None,
            "log_url": None,
            "subject": "",
            "body": "",
            "highlights": [],
            "risks": [],
            "next_week": [],
            "email_sent": False,
            "live_test": live_test,
            "dry_run": dry_run,
            "error": str(exc),
        }

    # Step 4: send + log
    subject = f"[TEST] {subject}" if live_test else subject
    title_prefix = "[TEST] " if live_test else ""
    email_sent = False
    log_page_id: str | None = None
    log_url: str | None = None

    if not dry_run:
        try:
            email_sent = send_email(subject=subject, body=body)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Email send raised: %s", type(exc).__name__)
            email_sent = False

        try:
            log_page_id = log_to_notion(
                subject=subject,
                highlights=update.highlights,
                risks=update.risks,
                next_week=update.next_week,
                sources_used=source_names,
                title_prefix=title_prefix,
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning("Notion log raised: %s", type(exc).__name__)

        if log_page_id:
            log_url = f"https://www.notion.so/{log_page_id.replace('-', '')}"

    # Step 5: state mark_completed
    if _state_available():
        try:
            from insightpulse import state as _state

            _state.mark_completed(
                period_key=period_key,
                subject=subject,
                body=body,
                highlights=update.highlights,
                risks=update.risks,
                next_week=update.next_week,
                sources=source_names,
                email_status=_email_status(dry_run, email_sent),
                log_page_id=log_page_id,
                log_url=log_url,
            )
        except Exception as exc:  # noqa: BLE001
            logger.debug("state.mark_completed failed: %s", type(exc).__name__)

    return {
        "period_key": period_key,
        "period_start": config.period_start.isoformat(),
        "period_end": config.period_end.isoformat(),
        "subject": subject,
        "body": body,
        "highlights": update.highlights,
        "risks": update.risks,
        "next_week": update.next_week,
        "sources": source_names,
        "email_sent": email_sent,
        "log_page_id": log_page_id,
        "log_url": log_url,
        "live_test": live_test,
        "dry_run": dry_run,
    }


# ============================================================
# Helpers
# ============================================================


def _email_status(dry_run: bool, email_sent: bool) -> str:
    if dry_run:
        return "skipped"
    return "sent" if email_sent else "failed"


def _record_failure(
    *,
    period_key: str,
    sources: list[str],
    llm_provider: str | None,
    llm_model: str | None,
    exc: BaseException,
) -> None:
    """Record a failed run to the state store so callers can poll for status."""
    if not _state_available():
        return
    try:
        from insightpulse import state as _state

        _state.init_db()
        _state.mark_completed(
            period_key=period_key,
            subject="",
            body="",
            highlights=[],
            risks=[],
            next_week=[],
            sources=sources,
            email_status="failed",
            log_page_id=None,
            log_url=None,
        )
    except Exception:  # noqa: BLE001
        pass  # state store unavailable; nothing more we can do
