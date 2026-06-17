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

# ICP weights for the yhat/demo-lead-scoring dataset (100k leads)
ICP_WEIGHTS_YHAT = {
    "attended_webinar": 0.30,
    "registered_for_webinar": 0.20,
    "completed_form": 0.10,
    "visited_pricing": 0.08,
    "acquisition_channel_paid_leads": 0.12,
    "company_size_mid_large": 0.12,
    "industry_high_value": 0.08,
}

# ICP weights for the Kaggle "Lead Scoring X Education" dataset (9,240 leads)
ICP_WEIGHTS_KAGGLE = {
    # Binary / categorical signals
    "working_professional": 0.20,      # Working Professional =91.6% conv vs 37% overall
    "lead_quality_high": 0.15,        # High in Relevance = 94.7% conv
    "lead_add_form": 0.15,            # Lead Add Form = 92.5% conv
    "welingak_reference": 0.10,        # Welingak Website/Reference = 90%+ conv
    "had_phone_conversation": 0.10,   # Had a Phone Conversation = 73.3% conv
    "sms_sent": 0.08,                 # SMS Sent = 62.9% conv (active engagement)
    "total_time_website_high": 0.12,  # More time = more engaged
    "total_visits_high": 0.05,        # More visits = more engaged
    "activity_score_high": 0.05,      # Higher Asymmetrique score = stronger profile
}


def _detect_dataset(df: pd.DataFrame) -> str:
    """Return 'yhat', 'kaggle', or 'unknown' based on column names."""
    cols = set(df.columns)
    if {"attended_webinar", "registered_for_webinar", "acquisition_channel", "company_size"} <= cols:
        return "yhat"
    if {"Lead Origin", "Lead Source", "Converted", "What is your current occupation", "Lead Quality"} <= cols:
        return "kaggle"
    return "unknown"


def _score_yhat(row: pd.Series) -> tuple[float, dict]:
    signals = {}
    score = 0.0
    score += ICP_WEIGHTS_YHAT["attended_webinar"] * float(row.get("attended_webinar", 0))
    signals["attended_webinar"] = bool(row.get("attended_webinar", 0))
    score += ICP_WEIGHTS_YHAT["registered_for_webinar"] * float(row.get("registered_for_webinar", 0))
    signals["registered_for_webinar"] = bool(row.get("registered_for_webinar", 0))
    score += ICP_WEIGHTS_YHAT["completed_form"] * float(row.get("completed_form", 0))
    signals["completed_form"] = bool(row.get("completed_form", 0))
    score += ICP_WEIGHTS_YHAT["visited_pricing"] * float(row.get("visited_pricing", 0))
    signals["visited_pricing"] = bool(row.get("visited_pricing", 0))
    is_paid = float(row.get("acquisition_channel", "") == "Paid Leads")
    score += ICP_WEIGHTS_YHAT["acquisition_channel_paid_leads"] * is_paid
    signals["acquisition_channel_paid_leads"] = bool(is_paid)
    cs = str(row.get("company_size", ""))
    cs_order = ["1-10", "11-50", "51-100", "101-250", "251-1000", "1000-10000", "10001+"]
    cs_idx = cs_order.index(cs) if cs in cs_order else -1
    is_mid_large = float(cs_idx >= 3)
    score += ICP_WEIGHTS_YHAT["company_size_mid_large"] * is_mid_large
    signals["company_size_mid_large"] = bool(is_mid_large)
    high_value = ["Financial Services", "Web & Internet"]
    is_hv = float(cs in high_value)
    score += ICP_WEIGHTS_YHAT["industry_high_value"] * is_hv
    signals["industry_high_value"] = bool(is_hv)
    return round(score * 100, 1), signals


def _score_kaggle(row: pd.Series) -> tuple[float, dict]:
    """
    Score a lead from the Kaggle Lead Scoring dataset.
    Available signals with proven conversion lift:
      - Working Professional: 91.6% conv (vs 38.5% baseline)
      - High in Relevance / Might be (Lead Quality): 94.7% / 75.6%
      - Lead Add Form: 92.5%
      - Welingak Website / Reference: 98.6% / 91.8%
      - Had a Phone Conversation: 73.3%
      - SMS Sent: 62.9%
      - Total Time on Website (continuous)
      - TotalVisits (continuous)
      - Asymmetrique Activity Score (continuous)
    """
    signals = {}
    score = 0.0
    w = ICP_WEIGHTS_KAGGLE

    occ = str(row.get("What is your current occupation", ""))
    is_wp = float(occ == "Working Professional")
    score += w["working_professional"] * is_wp
    signals["working_professional"] = bool(is_wp)

    lq = str(row.get("Lead Quality", ""))
    is_hq = float(lq == "High in Relevance")
    is_mq = float(lq == "Might be")
    score += w["lead_quality_high"] * is_hq
    score += w["lead_quality_high"] * 0.5 * is_mq  # partial credit for "Might be"
    signals["lead_quality_high"] = bool(is_hq or is_mq)

    origin = str(row.get("Lead Origin", ""))
    is_laf = float(origin == "Lead Add Form")
    score += w["lead_add_form"] * is_laf
    signals["lead_add_form"] = bool(is_laf)

    src = str(row.get("Lead Source", ""))
    is_wr = float(src in ("Welingak Website", "Reference"))
    score += w["welingak_reference"] * is_wr
    signals["welingak_reference"] = bool(is_wr)

    act = str(row.get("Last Activity", ""))
    is_pho = float(act == "Had a Phone Conversation")
    is_sms = float(act == "SMS Sent")
    score += w["had_phone_conversation"] * is_pho
    score += w["sms_sent"] * is_sms
    signals["had_phone_conversation"] = bool(is_pho)
    signals["sms_sent"] = bool(is_sms)

    # Continuous: Total Time on Website — normalise by max ~2500
    try:
        time_secs = float(row.get("Total Time Spent on Website", 0) or 0)
        score += w["total_time_website_high"] * min(time_secs / 1000, 1.0)
        signals["total_time_website_high"] = time_secs > 500
    except (ValueError, TypeError):
        signals["total_time_website_high"] = False

    # Continuous: TotalVisits — normalise by max ~20
    try:
        visits = float(row.get("TotalVisits", 0) or 0)
        score += w["total_visits_high"] * min(visits / 10, 1.0)
        signals["total_visits_high"] = visits >= 5
    except (ValueError, TypeError):
        signals["total_visits_high"] = False

    # Continuous: Asymmetrique Activity Score — normalise by max ~20
    try:
        a_score = float(row.get("Asymmetrique Activity Score", 0) or 0)
        score += w["activity_score_high"] * min(a_score / 15, 1.0)
        signals["activity_score_high"] = a_score >= 12
    except (ValueError, TypeError):
        signals["activity_score_high"] = False

    return round(score * 100, 1), signals


def compute_icp_score(row: pd.Series) -> tuple[float, dict]:
    """Score a lead row. Dataset format is auto-detected."""
    cols = set(row.index)
    if {"attended_webinar", "registered_for_webinar", "acquisition_channel", "company_size"} <= cols:
        return _score_yhat(row)
    if {"Lead Origin", "Lead Source", "Converted", "What is your current occupation", "Lead Quality"} <= cols:
        return _score_kaggle(row)
    raise ValueError(f"Unknown dataset format. Columns: {list(row.index[:8])}...")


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

    # Detect dataset format
    fmt = _detect_dataset(df)
    print(f"🔍 Dataset format: {fmt}")

    # Normalise the converted column name (both datasets have it)
    if "Converted" in df.columns:
        df["converted"] = df["Converted"].astype(str).str.strip().map({"1": 1, "0": 0, "yes": 1, "no": 0})

    # Compute ICP score
    print("🎯 Computing ICP scores...")
    results = df.apply(lambda row: compute_icp_score(row), axis=1, result_type="expand")
    df["icp_score"] = results[0]

    print(f"   Score range: {df['icp_score'].min():.0f} – {df['icp_score'].max():.0f}")
    print(f"   Mean: {df['icp_score'].mean():.1f}  |  Median: {df['icp_score'].median():.1f}\n")

    # Tier assignment
    if fmt == "kaggle":
        df["tier"] = df["icp_score"].apply(
            lambda s: "enterprise" if s >= 50 else ("mid-market" if s >= 25 else "smb")
        )
    else:
        df["tier"] = df["icp_score"].apply(
            lambda s: "enterprise" if s >= 60 else ("mid-market" if s >= 30 else "smb")
        )

    # Tier summary
    overall_conv = df["converted"].mean()
    print("=" * 60)
    print(f"{'TIER':<15} {'N':>8}  {'AVG_ICP':>8}  {'CONV_RATE':>10}  {'LIFT':>6}")
    print("-" * 60)
    for tier in ["enterprise", "mid-market", "smb"]:
        subset = df[df["tier"] == tier]
        if len(subset) == 0:
            continue
        conv = subset["converted"].mean()
        lift = conv / max(overall_conv, 0.001)
        print(
            f"{tier:<15} {len(subset):>8,}  {subset['icp_score'].mean():>8.1f}  "
            f"{conv:>10.1%}  {lift:>5.1f}x"
        )
    print("=" * 60)
    print()

    # Top 10 unconverted enterprise leads
    unconverted_ent = df[(df["converted"] == 0) & (df["tier"] == "enterprise")]

    if fmt == "kaggle":
        # Kaggle: use Lead Number, Lead Origin, Lead Source, Last Activity
        top_leads = unconverted_ent.nlargest(10, "icp_score")[
            ["Lead Number", "Lead Origin", "Lead Source", "Last Activity", "What is your current occupation", "icp_score"]
        ]
        print("TOP 10 ENTERPRISE LEADS — READY FOR OUTREACH")
        print(f"{'#':<3} {'LEAD_ID':>12}  {'ORIGIN':<20} {'SOURCE':<20} {'LAST ACTIVITY':<25} {'ICP':>5}")
        print("-" * 95)
        for i, (_, row) in enumerate(top_leads.iterrows(), 1):
            print(
                f"  {i:<3} {int(row['Lead Number']):>12}  {str(row['Lead Origin'])[:20]:<20} "
                f"{str(row['Lead Source'])[:20]:<20} {str(row['Last Activity'])[:25]:<25} {row['icp_score']:>5.0f}"
            )
    else:
        # yhat: use name, mail, company_size, acquisition_channel, industry
        top_leads = unconverted_ent.nlargest(10, "icp_score")[
            ["name", "mail", "company_size", "acquisition_channel", "industry", "icp_score"]
        ]
        print("TOP 10 ENTERPRISE LEADS — READY FOR OUTREACH")
        print(f"{'#':<3} {'NAME':<25} {'SIZE':<12} {'CHANNEL':<15} {'INDUSTRY':<25} {'ICP':>5}")
        print("-" * 90)
        for i, (_, row) in enumerate(top_leads.iterrows(), 1):
            name = str(row.get("name", ""))[:24]
            size = str(row.get("company_size", ""))[:11]
            chan = str(row.get("acquisition_channel", ""))[:14]
            ind = str(row.get("industry", ""))[:24]
            print(f"  {i:<3} {name:<25} {size:<12} {chan:<15} {ind:<25} {row['icp_score']:>5.0f}")

    print()

    # Per-signal breakdown for kaggle
    if fmt == "kaggle":
        ent = df[df["tier"] == "enterprise"]
        print("ENTERPRISE TIER — SIGNAL BREAKDOWN")
        print(f"  Working Professional: {ent['What is your current occupation'].eq('Working Professional').mean():.1%}")
        print(f"  High Lead Quality:    {ent['Lead Quality'].eq('High in Relevance').mean():.1%}")
        print(f"  Lead Add Form:        {ent['Lead Origin'].eq('Lead Add Form').mean():.1%}")
        print(f"  Welingak/Reference:   {ent['Lead Source'].isin(['Welingak Website','Reference']).mean():.1%}")
        print(f"  Phone Conversation:   {ent['Last Activity'].eq('Had a Phone Conversation').mean():.1%}")
        print(f"  SMS Sent:             {ent['Last Activity'].eq('SMS Sent').mean():.1%}")
        print()

    # Work data for email synthesis
    new_leads = df
    converted = new_leads[new_leads["converted"] == 1]
    enterprise = new_leads[new_leads["tier"] == "enterprise"]
    top_ent = enterprise.nlargest(5, "icp_score")

    if fmt == "kaggle":
        ent_sample = "\n".join(
            f"  - Lead #{int(r['Lead Number'])} | ICP={r['icp_score']:.0f} | {r['Lead Origin']} | {r['Last Activity']}"
            for _, r in top_ent.iterrows()
        )
    else:
        ent_sample = "\n".join(
            f"  - {r.get('name','Unknown')} | ICP={r['icp_score']:.0f} | {r.get('acquisition_channel','?')} | {r.get('industry','?')}"
            for _, r in top_ent.iterrows()
        )

    work_data = f"""
PERIOD: 2026-06-09 to 2026-06-13
--- LINEAR (leads pipeline) ---
Completed (converted): {len(converted)} | In Progress (unconverted): {len(new_leads)-len(converted)} | Blocked: 0

Notable items:
  Enterprise leads (top 5 by ICP score):
{ent_sample}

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
• {len(enterprise)} enterprise leads identified — {enterprise['converted'].sum():.0f} already converted
• Top enterprise cohort: Lead #{int(top_ent.iloc[0]['Lead Number'])} and {len(top_ent)-1} others with ICP 50+
• MRR at $12,400 — {len(converted)} new conversions offset by standard churn

RISKS
• {len(new_leads)-len(converted)} unconverted leads in pipeline — majority are SMB tier
• 0 GitHub PRs shipped this week — lead scoring infrastructure not yet in production

NEXT WEEK
• Prioritize outreach to top 10 enterprise leads (ICP 50+)
• Ship lead scoring pipeline to production
• Launch ICP routing automation to separate enterprise vs. mid-market sequences

---
Generated by InsightPulse | Data from {fmt} lead dataset ({len(df):,} records)
"""
    print()
    print("=" * 60)
    print("📬 GENERATED EMAIL DRAFT (offline simulation)")
    print("=" * 60)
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
