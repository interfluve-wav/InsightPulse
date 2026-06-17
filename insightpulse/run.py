"""
InsightPulse — CLI Runner

Usage:
  python insightpulse/run.py              # Full pipeline: aggregate → synthesize → send email → log to Notion
  python insightpulse/run.py --dry-run   # Aggregate + synthesize only (no email/slack)
"""
from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from insightpulse import load_config
from insightpulse.data_aggregator import aggregate
from insightpulse.gmail_client import send_email
from insightpulse.llm_synthesizer import synthesize
from insightpulse.notion_logger import log_to_notion

logger = logging.getLogger(__name__)


def run_pipeline(dry_run: bool = False) -> bool:
    """
    Run the full InsightPulse pipeline:
    1. Aggregate data from all configured sources
    2. Synthesize via LLM
    3. Send email
    4. Log to Notion
    """
    config = load_config()

    # Step 1: Aggregate
    print("🔍 Aggregating data from configured sources...")
    data = aggregate(config)
    source_names = list(data.sources.keys())
    print(f"   Sources active: {source_names or 'None'}")

    if not source_names:
        print("⚠️  No data sources enabled. Add API keys to .env to get started.")

    # Step 2: Synthesize
    print("🤖 Synthesizing update via LLM...")
    update = synthesize(data)
    subject, body = update.to_email()
    print(f"\n📬 Generated update:\n{body}\n")

    if dry_run:
        print("✅ Dry run — email and Notion steps skipped")
        return True

    # Step 3: Send email
    print("📧 Sending email...")
    email_sent = send_email(subject=subject, body=body)
    if email_sent:
        print("   Email sent ✓")
    else:
        print("   Email failed — check credentials and .env config")

    # Step 4: Log to Notion
    print("📓 Logging to Notion...")
    page_id = log_to_notion(
        subject=subject,
        highlights=update.highlights,
        risks=update.risks,
        next_week=update.next_week,
        sources_used=source_names,
    )
    if page_id:
        print(f"   Notion page created ✓ (id: {page_id})")
    else:
        print("   Notion log skipped — check NOTION_LOG_PAGE_ID in .env")

    return email_sent


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="InsightPulse CLI")
    parser.add_argument("--dry-run", action="store_true", help="Skip email and Notion — show output only")
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s: %(message)s",
    )

    success = run_pipeline(dry_run=args.dry_run)
    sys.exit(0 if success else 1)
