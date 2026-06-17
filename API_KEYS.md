# InsightPulse — API Key Setup Guide

This guide covers every API you need to configure, where to get each key, and what permissions are required.

---

## Fireworks AI (LLM — Required)

**What it's used for:** All LLM synthesis (the actual stakeholder update generation)

**Get your key:**
1. Go to [fireworks.ai](https://fireworks.ai)
2. Sign up (free tier available — $0.28/1M tokens for DeepSeek V3)
3. Go to **Settings → API Keys**
4. Create a new key — name it `insightpulse`

**Free tier:** $0.28/1M input tokens, $0.28/1M output tokens. At typical usage (~500K tokens/month), this is ~$0.50/mo.

**Env var:**
```
FIREWORKS_API_KEY=fw_xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
```

**Model used:** `deepseek-v3` (default). You can change `LLM_MODEL` in `.env` to use a different Fireworks model.

---

## Gmail (Email — Optional but recommended)

**What it's used for:** Sending the generated update to stakeholders

**Option A: Gmail App Password (simplest — for personal Gmail)**

1. Enable 2-Factor Authentication on your Google Account
2. Go to [myaccount.google.com/apppasswords](https://myaccount.google.com/apppasswords)
3. Create a new App Password for "InsightPulse"
4. Copy the 16-character password (spaces don't matter)

**Option B: Gmail OAuth2 (for Workspace accounts)**

This requires setting up OAuth2 credentials in Google Cloud Console. More complex — only do this if you have a Google Workspace account and need stricter security.

**Env vars:**
```
GMAIL_FROM=your_email@gmail.com
GMAIL_APP_PASSWORD=xxxx xxxx xxxx xxxx
```

---

## Linear (Issues — Recommended)

**What it's used for:** Pulling completed, in-progress, and blocked issues

**Get your API key:**
1. Go to [linear.app](https://linear.app) → open your workspace
2. Click your avatar → **Settings → API**
3. Create a new personal API key — name it `InsightPulse`
4. Also note your **Team ID** from the URL (e.g. `TEAM-abc123`)

**Permissions needed:** Read access to issues, read access to your team's labels.

**Env vars:**
```
LINEAR_API_KEY=lin_api_xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
LINEAR_TEAM_ID=TEAM-xxxxxxxx
```

---

## GitHub (PRs — Recommended)

**What it's used for:** Counting merged PRs and deploy events

**Option A: Personal Access Token (for personal repos)**

1. Go to [github.com/settings/tokens](https://github.com/settings/tokens)
2. Generate new token (classic)
3. Select scopes: `repo` (full), `read:user`
4. Copy and save the token immediately (won't be shown again)

**Option B: GitHub App (for org repos — more granular)**

1. Create a GitHub App in your org settings
2. Install it on the repos you want to access
3. Use the installation token for API calls

**Option C: Fine-grained PAT (recommended for orgs)**

1. Go to [github.com/settings/tokens](https://github.com/settings/tokens)
2. Generate new token → select "Fine-grained"
3. Choose: specific repos, permissions: `contents: read`, `pull_requests: read`
4. This is more secure than classic PATs for org repos

**Env vars:**
```
GITHUB_TOKEN=ghp_xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
GITHUB_REPOS=owner/repo1,owner/repo2    # optional — leave empty for all
GITHUB_ORG=your-org-name                # optional — use instead of repos
```

---

## Notion (Pages — Optional)

**What it's used for:** Logging generated updates as a historical record

**Get your API key:**
1. Go to [notion.so/my-integrations](https://www.notion.so/my-integrations)
2. Create a new integration — name it `InsightPulse`
3. Select the workspace
4. Copy the **Internal Integration Token**
5. **Important:** Share the pages you want to log to by opening them in Notion → Share → invite `InsightPulse`

**Get your Log Page ID:**
1. Open the page you want to log under (or create a new one)
2. Copy the page ID from the URL: `notion.so/workspace/PAGE-ID-HERE`
3. The ID is the last 32-character hex string (with hyphens)

**Env vars:**
```
NOTION_API_KEY=secret_xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
NOTION_LOG_PAGE_ID=xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx
```

---

## Stripe (Revenue — Optional)

**What it's used for:** Pulling MRR, new customers, churn into the update

**Get your API key:**
1. Go to [dashboard.stripe.com/apikeys](https://dashboard.stripe.com/apikeys)
2. Use the **Secret key** (starts with `sk_live_` for production, `sk_test_` for test)
3. Keep this key secret — never expose it client-side

**Free tier:** Test mode is free. Live mode usage is per-API-call (very cheap at low volume).

**Env var:**
```
STRIPE_API_KEY=sk_live_xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
```

---

## Slack (Optional)

**What it's used for:** Scanning #wins and #blockers channels for additional context

**Get your Bot Token:**
1. Go to [api.slack.com/apps](https://api.slack.com/apps) → Create New App → From scratch
2. Name it `InsightPulse`, pick your workspace
3. Under **OAuth & Permissions**, add these scopes:
   - `channels:history` — read messages in public channels
   - `groups:history` — read messages in private channels
4. Install to workspace → copy the **Bot User OAuth Token** (starts with `xoxb-`)
5. Invite the bot to the channels you want to scan (`/invite @InsightPulse` in each channel)

**Env vars:**
```
SLACK_BOT_TOKEN=xoxb-xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
SLACK_SCAN_CHANNELS=wins,blockers    # comma-separated channel names (no #)
```

---

## n8n (Optional — for production scheduling)

**What it's used for:** Running the pipeline on a schedule instead of manually

n8n is the workflow orchestrator. If you're using the React frontend for testing, you don't need n8n yet. The frontend + FastAPI server replaces the n8n scheduling layer.

For n8n setup later, see `n8n/README.md`.

---

## Quick-Start: Minimum Viable Config

To get a working pipeline, you only need **Fireworks** + at least one data source:

```
# Required
FIREWORKS_API_KEY=fw_xxx...

# Pick at least one
LINEAR_API_KEY=lin_xxx...
LINEAR_TEAM_ID=TEAM-xxx
GITHUB_TOKEN=ghp_xxx...
# OR
NOTION_API_KEY=secret_xxx...
NOTION_LOG_PAGE_ID=xxx-xxx

# Optional (for email send)
GMAIL_FROM=you@gmail.com
GMAIL_APP_PASSWORD=xxxx xxxx xxxx xxxx
```

Start the server:
```bash
cd ~/Documents/Developer/InsightPulse
source .venv/bin/activate
python api_server.py
```

Start the frontend:
```bash
cd ~/Documents/Developer/InsightPulse/frontend
npm install
npm run dev
```

Open [http://localhost:5173](http://localhost:5173) to use the UI.
