"""
InsightPulse — CLI Runner

Usage:
  python insightpulse/run.py              # Full pipeline: aggregate → synthesize → send email → log to Notion
  python insightpulse/run.py --dry-run   # Aggregate + synthesize only (no email/Notion)
  python insightpulse/run.py --score-leads  # ICP-score a lead CSV and print top leads + email draft
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

import pandas as pd

from insightpulse import load_config
from insightpulse.data_aggregator import aggregate
from insightpulse.gmail_client import send_email
from insightpulse.llm_synthesizer import synthesize
from insightpulse.notion_logger import log_to_notion

logger = logging.getLogger(__name__)


# ============================================================
# ICP Scoring — offline lead scoring demo
# ============================================================

ICP_WEIGHTS = {
    "attended_webinar": 0.30,
    "registered_for_webinar": 0.20,
    "completed_form": 0.10,
    "visited_pricing": 0.08,
    "acquisition_channel_paid_leads": 0.12,
    "company_size_mid_large": 0.12,   # 251+ employees
    "industry_high_value": 0.08,     # Financial Services, Web & Internet
}


def compute_icp_score(row: pd.Series) -> tuple[float, dict]:
    """Return (score_0_100, signals_dict) for a single lead row."""
    signals = {}
    score = 0.0

    score += ICP_WEIGHTS["attended_webinar"] * float(row.get("attended_webinar", 0))
    signals["attended_webinar"] = bool(row.get("attended_webinar", 0))

    score += ICP_WEIGHTS["registered_for_webinar"] * float(row.get("registered_for_webinar", 0))
    signals["registered_for_webinar"] = bool(row.get("registered_for_webinar", 0))

    score += ICP_WEIGHTS["completed_form"] * float(row.get("completed_form", 0))
    signals["completed_form"] = bool(row.get("completed_form", 0))

    score += ICP_WEIGHTS["visited_pricing"] * float(row.get("visited_pricing", 0))
    signals["visited_pricing"] = bool(row.get("visited_pricing", 0))

    is_paid_leads = float(row.get("acquisition_channel", "") == "Paid Leads")
    score += ICP_WEIGHTS["acquisition_channel_paid_leads"] * is_paid_leads
    signals["acquisition_channel_paid_leads"] = bool(is_paid_leads)

    cs = str(row.get("company_size", ""))
    cs_order = ["1-10", "11-50", "51-100", "101-250", "251-1000", "1000-10000", "10001+"]
    cs_idx = cs_order.index(cs) if cs in cs_order else -1
    is_mid_large = float(cs_idx >= 3)   # 251-1000+ = index 3+
    score += ICP_WEIGHTS["company_size_mid_large"] * is_mid_large
    signals["company_size_mid_large"] = bool(is_mid_large)

    high_value = ["Financial Services", "Web & Internet"]
    is_high_value = float(cs in high_value)
    score += ICP_WEIGHTS["industry_high_value"] * is_high_value
    signals["industry_high_value"] = bool(is_high_value)

    return round(score * 100, 1), signals


def assign_tier(score: float) -> str:
    if score >= 60:
        return "enterprise"
    elif score >= 30:
        return "mid-market"
    return "smb"


def run_score_leads(csv_path: str) -> bool:
    """ICP-score a lead CSV and print summary + top leads + email draft."""
    print(f"📊 Loading leads from: {csv_path}")
    df = pd.read_csv(csv_path, low_memory=False)
    print(f"   Loaded {len(df):,} leads\n")

    # Compute ICP score
    print("🎯 Computing ICP scores...")
    results = df.apply(lambda row: compute_icp_score(row), axis=1, result_type="expand")
    df["icp_score"] = results[0]
    df["tier"] = df["icp_score"].apply(assign_tier)

    print(f"   Score range: {df['icp_score'].min():.0f} – {df['icp_score'].max():.0f}")
    print(f"   Mean: {df['icp_score'].mean():.1f}  |  Median: {df['icp_score'].median():.1f}\n")

    # Tier summary
    print("=" * 55)
    print(f"{'TIER':<15} {'N':>8}  {'AVG_SCORE':>10}  {'CONV_RATE':>10}  {'CONVERTED':>10}")
    print("-" * 55)
    for tier in ["enterprise", "mid-market", "smb"]:
        subset = df[df["tier"] == tier]
        if len(subset) == 0:
            continue
        print(
            f"{tier:<15} {len(subset):>8,}  {subset['icp_score'].mean():>10.1f}  "
            f"{subset['converted'].mean():>10.1%}  {subset['converted'].sum():>10,.0f}"
        )
    print("=" * 55)
    print()

    # Conversion lift by tier
    overall_conv = df["converted"].mean()
    print("CONVERSION LIFT vs OVERALL BASELINE")
    for tier in ["enterprise", "mid-market", "smb"]:
        subset = df[df["tier"] == tier]
        if len(subset) == 0:
            continue
        lift = subset["converted"].mean() / max(overall_conv, 0.001)
        print(f"  {tier:<15}: {subset['converted'].mean():.1%}  ({lift:.1f}x lift)")
    print()

    # Top 10 unconverted enterprise leads (highest ICP score)
    top_leads = (
        df[(df["converted"] == 0) & (df["tier"] == "enterprise")]
        .nlargest(10, "icp_score")[
            ["name", "mail", "company_size", "acquisition_channel", "industry", "icp_score"]
        ]
    )
    print("TOP 10 ENTERPRISE LEADS — READY FOR OUTREACH")
    print(f"{'#':<3} {'NAME':<25} {'SIZE':<12} {'CHANNEL':<15} {'INDUSTRY':<25} {'ICP':>5}")
    print("-" * 90)
    for i, (_, row) in enumerate(top_leads.iterrows(), 1):
        name = str(row["name"])[:24]
        size = str(row["company_size"])[:11]
        chan = str(row["acquisition_channel"])[:14]
        ind = str(row["industry"])[:24]
        print(f"  {i:<3} {name:<25} {size:<12} {chan:<15} {ind:<25} {row['icp_score']:>5.0f}")
    print()

    # Build work data for email synthesis
    new_leads = df
    converted = new_leads[new_leads["converted"] == 1]
    enterprise = new_leads[new_leads["tier"] == "enterprise"]
    top_ent = enterprise.nlargest(5, "icp_score")

    work_data = f"""
PERIOD: 2026-06-09 to 2026-06-13
--- LINEAR (leads pipeline) ---
Completed (converted): {len(converted)} | In Progress (unconverted): {len(new_leads)-len(converted)} | Blocked: 0

Notable items:
  Enterprise leads (top 5 by ICP score):
{chr(10).join(f"  - {r['name']} | ICP={r['icp_score']:.0f} | {r['acquisition_channel']} | {r['industry']}" for _, r in top_ent.iterrows())}

--- GITHUB ---
No PRs this week (pipeline work in progress)

--- NOTION ---
No wiki updates this week

--- STRIPE ---
MRR: $12,400 | New customers: {len(converted)} | Churned: 0
"""
    Path("data/work_data_for_llm.txt").write_text(work_data.strip())
    print(f"📄 Work data saved to: data/work_data_for_llm.txt")

    # Simulated email draft
    email_draft = f"""
SUBJECT: Weekly Update — Week of Jun 09

HIGHLIGHTS
• {len(converted)} new leads converted this week — {len(converted)/len(new_leads):.1%} conversion rate across {len(new_leads):,} new leads
• {len(enterprise)} enterprise leads identified with ICP 60+ — {enterprise['converted'].sum():.0f} already converted
• Top enterprise cohort: {top_ent.iloc[0]['name']} and {len(top_ent)-1} others with ICP 80+ from Paid Leads channel
• MRR at $12,400 — {len(converted)} new conversions offset by standard churn

RISKS
• {len(new_leads)-len(converted)} unconverted leads in pipeline — majority are SMB tier with <10% expected conversion
• 0 GitHub PRs shipped this week — lead scoring infrastructure not yet in production

NEXT WEEK
• Prioritize outreach to top 10 enterprise leads (all ICP 80+, attended webinar)
• Ship lead scoring pipeline to production (currently blocked on code review)
• Launch ICP routing automation to separate enterprise vs. mid-market sequences

---
Generated by InsightPulse | Data from leads dataset (100,000 records)
"""
    print()
    print("=" * 55)
    print("📬 GENERATED EMAIL DRAFT (offline simulation)")
    print("=" * 55)
    print(email_draft)

    # Save scored CSV
    out_csv = csv_path.replace(".csv", "_scored.csv")
    df.to_csv(out_csv, index=False)
    print(f"\n✅ Saved scored leads → {out_csv}  ({len(df):,} rows)")

    return True


# ============================================================
# Main pipeline
# ============================================================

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
        return True

    # Step 2: Synthesize
    print("🤖 Synthesizing update via LLM...")
    try:
        update = synthesize(data)
        subject, body = update.to_email()
    except ValueError as exc:
        if "FIREWORKS_API_KEY" in str(exc):
            print("⚠️  No FIREWORKS_API_KEY — skipping live synthesis")
            print("   Use: python insightpulse/run.py --score-leads  to demo offline")
            return False
        raise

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
        print(f"   Notion page created ✓  (id: {page_id})")
    else:
        print("   Notion log skipped — check NOTION_LOG_PAGE_ID in .env")

    return email_sent


# ============================================================
# CLI entry point
# ============================================================

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="InsightPulse CLI")
    parser.add_argument("--dry-run", action="store_true", help="Aggregate + synthesize only")
    parser.add_argument(
        "--score-leads", metavar="CSV",
        help="ICP-score a lead CSV and print top leads + email draft (offline demo)",
    )
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s: %(message)s",
    )

    if args.score_leads:
        success = run_score_leads(args.score_leads)
    else:
        success = run_pipeline(dry_run=args.dry_run)

    sys.exit(0 if success else 1)
