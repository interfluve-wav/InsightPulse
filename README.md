# InsightPulse — Automated Stakeholder Update Pipeline

> Pulls data from Linear, GitHub, Notion, Stripe → LLM synthesizes a structured weekly update → sends via Gmail → logs to Notion.

**Stack:** Python + n8n + Fireworks AI + Gmail API + Notion API  
**Cost:** ~$0.50/month | **Time to MVP:** ~4–6 hrs

---

## Two Modes

### Offline — ICP Lead Scoring (`--score-leads`)
**No API keys needed.** Score any lead CSV against an ICP model, get tier assignments, top leads for outreach, and an email draft — all computed locally.

```bash
# Download sample data
curl -L -o data/leads_and_customers.csv \
  "https://raw.githubusercontent.com/yhat/demo-lead-scoring/master/data/leads-and-customers.csv"

# Score leads and generate email draft
python insightpulse/run.py --score-leads data/leads_and_customers.csv
```

Sample output from 100,000 leads:
- Enterprise tier (ICP ≥ 60): **90.4% conversion rate** (4.0× lift vs baseline)
- Mid-Market tier (ICP 30–59): 21.5% conversion rate
- SMB tier (ICP < 30): 10.1% conversion rate

---

### Online — Full Pipeline (needs API keys)
Cron-triggered, fully automated: pulls live data from your tools → LLM synthesis → Gmail send → Notion log.

```bash
cp .env.example .env
# Fill in: FIREWORKS_API_KEY, GMAIL_APP_PASSWORD, LINEAR_API_KEY, etc.

python insightpulse/run.py              # Full pipeline
python insightpulse/run.py --dry-run   # Test: aggregate + synthesize, skip send/log
```

---

## The Problem It Solves

PMs and analysts spend **2–3 hrs/week** pulling numbers from 5 different tools into a weekly status update:

```
Open Linear  → filter completed issues  → copy-paste
Open GitHub  → count merged PRs          → copy-paste
Open Notion  → check wiki changes        → copy-paste
Format Gmail  → send
```

InsightPulse automates the data-pulling and synthesis. The human reviews and sends.

---

## The Product Insight

**The structured format is the product.** Every manager accepts this three-section structure without editing:

| Section | What goes in it |
|---|---|
| **HIGHLIGHTS** | What shipped, what moved forward — specific, active voice |
| **RISKS** | What's blocked or behind schedule — not optional |
| **NEXT WEEK** | 2–3 most important things coming up |

This isn't arbitrary — it's the structure Sprint Retrospectives and weekly 1:1 agendas converge on naturally.

---

## Architecture

```
┌─────────────────────────────────────────────────────────────┐
│  [Cron: Friday 8am]  OR  python run.py --score-leads      │
└─────────────────────────────────────────────────────────────┘
                              │
            ┌─────────────────┴──────────────────┐
            │                                   │
   ┌────────▼────────┐              ┌────────────▼─────────┐
   │ data_aggregator │              │ --score-leads mode   │
   │ (Linear/GH/     │              │ ICP scorer + email  │
   │  Notion/Stripe) │              │ draft (fully offline)│
   └────────┬────────┘              └─────────────────────┘
            │                                   │
   ┌────────▼────────────────────────────────────────────┐
   │ LLM Synthesize (Fireworks AI — DeepSeek V3)         │
   └────────┬────────────────────────────────────────────┘
            │
   ┌────────┴────────┐   ┌────────────┐   ┌──────────┐
   │ Gmail Send      │   │ Notion Log │   │ Slack    │
   └─────────────────┘   └────────────┘   └──────────┘
```

### n8n Orchestration (production)
```
[Cron: Friday 8am]
  → [Python: data_aggregator.py → raw JSON]
  → [LLM: synthesize → structured update]
  → [Gmail: send to stakeholders]
  → [Notion: append to log page]
```

---

## Source Integrations

| Source | What it pulls | Required |
|---|---|---|
| **Linear** | Completed + in-progress issues, blocked | `LINEAR_API_KEY` |
| **GitHub** | Merged PRs this week | `GITHUB_TOKEN` |
| **Notion** | Recently edited pages | `NOTION_API_KEY` |
| **Stripe** | MRR, new customers, churn | `STRIPE_API_KEY` |
| **Slack** | #wins and #blockers messages | `SLACK_BOT_TOKEN` |

All optional — configure only the tools your team uses.

---

## Getting Started

### 1. Clone and set up

```bash
git clone https://github.com/your-username/InsightPulse.git
cd InsightPulse
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### 2. Configure environment

```bash
cp .env.example .env
# Edit .env with your API keys
```

Minimum needed for online pipeline:
```
FIREWORKS_API_KEY=fw_xxx...
GMAIL_APP_PASSWORD=xxxx...
GMAIL_FROM=you@gmail.com
EMAIL_RECIPIENTS=manager@company.com,skip@company.com
```

### 3. Run

```bash
# --- Offline ICP scoring demo (no API keys needed) ---
python insightpulse/run.py --score-leads data/leads_and_customers.csv

# --- Online pipeline (needs API keys) ---
python insightpulse/run.py --dry-run   # test without sending
python insightpulse/run.py              # live run

# --- n8n (production scheduling) ---
# Import n8n/insightpulse_workflow.json into n8n and activate
```

---

## ICP Scoring — How It Works

The `--score-leads` mode scores each lead against a configurable ICP (Ideal Customer Profile).

**Default ICP weights** (derived from EDA on the demo dataset):

| Signal | Weight | Observed Lift |
|---|---|---|
| `attended_webinar` | 30% | 5.94× |
| `registered_for_webinar` | 20% | 4.60× |
| `acquisition_channel=Paid Leads` | 12% | 2.00× |
| `company_size` 251+ employees | 12% | 1.50× |
| `completed_form` | 10% | 1.27× |
| `visited_pricing` | 8% | 1.26× |
| `industry` Financial/Web | 8% | 1.20× |

**Tier assignment:**
- Enterprise: ICP score ≥ 60
- Mid-Market: ICP score 30–59
- SMB: ICP score < 30

**Required CSV columns:** `attended_webinar`, `registered_for_webinar`, `completed_form`, `visited_pricing`, `acquisition_channel`, `company_size`, `industry`, `converted` (optional, for validation).

---

## Output Format

### ICP Score Output (`--score-leads`)
```
TOP 10 ENTERPRISE LEADS — READY FOR OUTREACH
  1  Megan Blankenship    1000-10000   Paid Leads   Financial Services   ICP=92
  2  Diane Peters         101-250      Paid Leads   Web & Internet       ICP=92
  3  Kimberly Rodriguez   101-250      Paid Leads   Financial Services   ICP=92
  ...
```

### Stakeholder Email (online pipeline)
```
SUBJECT: Weekly Update — Week of Jun 09

HIGHLIGHTS
• 105 new leads converted this week — 21% conversion rate
• 10 enterprise leads identified with ICP 80+, all from Paid Leads channel
• MRR at $12,400 — 105 new conversions offset by churn

RISKS
• 395 unconverted leads in pipeline — majority are SMB tier with <10% expected conversion
• 0 GitHub PRs shipped this week — pipeline not yet in production

NEXT WEEK
• Prioritize outreach to top 10 enterprise leads (ICP 80+, attended webinar)
• Ship lead scoring pipeline to production

---
Generated by InsightPulse | Data from Linear, GitHub, Notion, Stripe
```

---

## Project Structure

```
InsightPulse/
├── README.md
├── requirements.txt
├── .env.example
├── .gitignore
├── insightpulse/
│   ├── __init__.py
│   ├── config.py                 ← Config loading, date range, source flags
│   ├── models.py                 ← WorkItem, TeamMetrics, AggregatedData, SynthesizedUpdate
│   ├── prompts.py                ← SYNTHESIS_PROMPT (HIGHLIGHTS/RISKS/NEXT WEEK)
│   ├── data_aggregator.py        ← Linear, GitHub, Notion, Stripe, Slack fetchers
│   ├── llm_synthesizer.py        ← Fireworks AI synthesis + output parsing
│   ├── gmail_client.py            ← Gmail SMTP send (App Password auth)
│   ├── notion_logger.py           ← Notion page append + log DB creation
│   └── run.py                    ← CLI: full pipeline + --score-leads
├── n8n/
│   ├── insightpulse_workflow.json
│   └── README.md
├── data/                         ← Download lead CSVs here
│   └── leads_and_customers.csv   ← Download from GitHub (see --score-leads)
└── tests/
    └── test_data_aggregator.py
```

---

## Cost Breakdown

| Service | Free Tier | Monthly Cost |
|---|---|---|
| n8n Cloud | 500 executions/mo | $0 |
| Fireworks AI (DeepSeek V3) | $0.28/1M input, $0.28/1M output | ~$0.50 |
| Gmail | Free (personal or Workspace) | $0 |
| Notion | Free | $0 |
| Linear | Free (up to 250 entities) | $0 |
| GitHub | Free (public repos) | $0 |
| **Total** | | **~$0.50/mo** |

---

## Contributing

PRs welcome. Please include tests for any new data source integrations.

---

## Tags
#automation #stakeholder-updates #n8n #llm #python #business-analytics #product-management #lead-scoring #icp #fireworks-ai
