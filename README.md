# InsightPulse — Automated Stakeholder Update Pipeline

> Pulls data from Linear, GitHub, Notion (and more) → LLM synthesizes a structured weekly stakeholder update → sends via Gmail → logs to Notion.

**Stack:** Python + n8n + Fireworks AI + Gmail API + Notion API  
**Cost:** $0/month | **Time to MVP:** ~4–6 hrs

---

## The Problem It Solves

PMs and analysts spend **2–3 hrs/week** pulling numbers from 5 different tools into a weekly status update. The manual version:

```
Open Linear → filter completed issues → copy-paste
Open GitHub → count merged PRs → copy-paste
Open Notion → check project wiki changes → copy-paste
Format in Gmail → send
```

InsightPulse automates the data-pulling and synthesis. The human writes the narrative.

---

## The Product Insight

**The structured format is the product.** Every manager accepts this three-paragraph structure without editing:

1. **Highlights** — What shipped, what moved forward
2. **Risks** — What's blocked, what's behind schedule
3. **Next Week** — The 2–3 most important things coming up

This isn't arbitrary — it's the structure Sprint Retrospectives and weekly 1:1 agendas converge on naturally. It's familiar, scannable, and actionable.

---

## Architecture

```
┌──────────────────────────────────────────────────────────────────┐
│                         InsightPulse                              │
│                                                                   │
│  ┌──────────┐  ┌──────────┐  ┌──────────┐  ┌──────────┐         │
│  │ Linear   │  │ GitHub   │  │ Notion   │  │ Stripe   │  ...    │
│  │ Issues   │  │ PRs      │  │ Pages    │  │ MRR      │         │
│  └────┬─────┘  └────┬─────┘  └────┬─────┘  └────┬─────┘         │
│       │             │             │             │                 │
│       └─────────────┴─────────────┴─────────────┘                 │
│                           │                                        │
│                    Data Aggregator                                │
│                    (Python, all sources)                          │
│                           │                                        │
│       ┌───────────────────┴───────────────────┐                   │
│       │                                       │                   │
│  ┌────▼─────┐                         ┌──────▼──────┐            │
│  │  SQLite  │                         │ LLM Synth   │            │
│  │  State   │                         │ (Fireworks) │            │
│  │  Store   │                         └──────┬──────┘            │
│  └─────────┘                                │                    │
│                                            │                    │
│                    ┌───────────────────────┼─────────────────┐  │
│                    │                       │                  │  │
│               ┌────▼─────┐          ┌──────▼──────┐   ┌─────▼─────┐
│               │  Gmail   │          │   Notion    │   │  Slack     │
│               │  Send    │          │   Log       │   │  (optional)│
│               └──────────┘          └─────────────┘   └───────────┘
└──────────────────────────────────────────────────────────────────┘
```

### Data Flow (n8n orchestrates the Python scripts)

```
[Cron: Friday 8am]
  → [Trigger Webhook]
  → [Run data_aggregator.py → raw JSON]
  → [LLM Synthesize: prompt + raw JSON → structured email]
  → [Send Gmail]
  → [Log to Notion]
```

---

## Source Integrations

| Source | What it pulls | Auth |
|---|---|---|
| **Linear** | Completed issues, in-progress, blocked | `LINEAR_API_KEY` |
| **GitHub** | Merged PRs, deploy events | `GITHUB_TOKEN` |
| **Notion** | Page changes, database entries | `NOTION_API_KEY` |
| **Stripe** | MRR, churn, new accounts | `STRIPE_API_KEY` |
| **Slack** | Messages in #wins, #blockers | `SLACK_BOT_TOKEN` |

All integrations are optional — configure only the tools your team actually uses.

---

## Getting Started

### Prerequisites

- Python 3.10+
- n8n (cloud or self-hosted)
- Fireworks AI account (free tier: $0.50/mo at typical usage)
- Accounts for each data source you want to connect

### 1. Clone and set up virtual environment

```bash
git clone https://github.com/your-username/InsightPulse.git
cd InsightPulse
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### 2. Configure environment variables

```bash
cp .env.example .env
# Edit .env with your API keys
```

See [`.env.example`](.env.example) for all required variables.

### 3. Run the data aggregator (stand-alone test)

```bash
python insightpulse/data_aggregator.py
# Output: raw JSON of all gathered data
```

### 4. Run the synthesis (stand-alone test)

```bash
python insightpulse/llm_synthesizer.py --input data_sample.json
# Output: formatted email text
```

### 5. Import the n8n workflow

1. Open n8n → New Workflow
2. Import from JSON: `n8n/insightpulse_workflow.json`
3. Configure your credentials in n8n
4. Activate the workflow

---

## Project Structure

```
InsightPulse/
├── README.md
├── LICENSE
├── requirements.txt
├── .env.example
├── insightpulse/
│   ├── __init__.py
│   ├── data_aggregator.py      # Pulls from all sources, returns dict
│   ├── llm_synthesizer.py      # Calls LLM, returns structured email
│   ├── gmail_client.py          # Sends email via Gmail API
│   ├── notion_logger.py         # Logs output to Notion
│   ├── prompts.py               # All LLM prompts (structured)
│   ├── models.py                # Pydantic models for type safety
│   └── config.py                # Config loading + validation
├── n8n/
│   ├── insightpulse_workflow.json
│   └── README.md
├── streamlit/
│   └── dashboard.py             # Optional: live preview dashboard
├── tests/
│   ├── test_data_aggregator.py
│   ├── test_llm_synthesizer.py
│   └── test_prompts.py
└── data/
    └── .gitkeep
```

---

## Output Format

InsightPulse generates updates in this structure:

```
SUBJECT: Weekly Update — [Week of Mon DD]

---
HIGHLIGHTS
• [Feature X] shipped to production (Linear #123)
• [PR #45] merged — adds dark mode to dashboard
• 3 new customers onboarded (Stripe)
• Notion wiki updated with new API docs

RISKS
• [Feature Y] is blocked on design review — waiting for @designer
• Database migration delayed 2 days due to unexpected schema conflict (GitHub #47)

NEXT WEEK
• Ship [Feature Z] — in final QA
• Kick off discovery for [Feature W]
• Resolve [Feature Y] blocker by Wednesday
---
Generated by InsightPulse | Data from Linear, GitHub, Notion, Stripe
```

---

## Customization Guide

### Change the LLM model

```python
# insightpulse/llm_synthesizer.py
MODEL = "deepseek-v3"  # or "gpt-4o", "accounts/fireworks/models/deepseek-v3"
```

### Add a new data source

1. Add a function in `insightpulse/data_aggregator.py`:

```python
def fetch_your_source(team_id: str, api_key: str) -> dict:
    # Your API call here
    return {"source": "your_source", "items": [...]}
```

2. Add it to `DATA_SOURCES` in `config.py`:

```python
DATA_SOURCES = [
    fetch_linear,
    fetch_github,
    fetch_your_source,  # Add here
]
```

### Change the email format

Edit `insightpulse/prompts.py` — the `SYNTHESIS_PROMPT` controls the output format.

---

## Cost Breakdown

| Service | Free Tier | Monthly Cost |
|---|---|---|
| n8n Cloud | 500 executions | $0 |
| Fireworks AI | $0.28/1M tokens (DeepSeek V3) | ~$0.50 at typical usage |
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
#automation #stakeholder-updates #n8n #llm #python #business-analytics #product-management #fireworks-ai
