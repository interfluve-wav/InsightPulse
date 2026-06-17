# n8n Workflow — InsightPulse

## Import Instructions

1. Open your n8n instance (cloud or self-hosted)
2. Click **New → Import from JSON**
3. Paste the contents of `insightpulse_workflow.json`
4. Configure credentials for each node:
   - **Gmail**: OAuth2 or App Password credentials
   - **Notion**: Integration token
   - **Slack**: Bot token (optional)
5. Set environment variables in n8n:
   - `EMAIL_RECIPIENTS` — comma-separated list
   - `GMAIL_FROM` — sender email
   - `NOTION_LOG_PAGE_ID` — the page ID to log under
   - `SLACK_CHANNEL` — optional, defaults to `#team-updates`
6. **Activate** the workflow

## Trigger Schedule

The workflow fires every **Friday at 8am UTC** via the Schedule Trigger.

To change the schedule, edit the cron expression:
- `0 8 * * 5` = 8:00am every Friday
- `0 9 * * 1` = 9:00am every Monday
- `0 8,17 * * *` = 8am and 5pm every day

## Manual Test Run

1. Open the workflow in n8n
2. Click **Test Workflow** (no trigger) to run it manually
3. Check your Gmail for the generated update
4. Check the Notion log page for the new entry

## Python Node Path

The `Data Aggregator (Python)` node uses a hardcoded path:

```
/path/to/InsightPulse
```

Update this to your actual deployment path, or set an n8n environment variable and use:

```python
import os
project_root = os.getenv("INSIGHTPULSE_PATH", "/path/to/InsightPulse")
sys.path.insert(0, project_root)
```

## Adding More Data Sources in n8n

To add a new source (e.g., Jira, Asana, HubSpot):

1. Add a new n8n node before the **LLM Synthesize** node
2. Fetch the data (HTTP Request node or Python node)
3. Append the results to the `raw_work_data` field
4. The LLM prompt receives all data combined
