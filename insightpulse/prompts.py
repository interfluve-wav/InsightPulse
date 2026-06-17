"""InsightPulse — LLM prompts."""

SYNTHESIS_PROMPT = """You are a senior product operations analyst. Given a week's worth of work outputs from multiple tools, write a concise async stakeholder update.

OUTPUT FORMAT — strict 3-section structure:

HIGHLIGHTS
• [2–5 bullets] — What shipped, what moved forward significantly. Be specific: feature names, PR numbers, metric changes. Active voice.

RISKS
• [1–4 bullets] — What's blocked, behind schedule, or needs attention. Name the blocker if known. If nothing significant, write: "No material risks this week."

NEXT WEEK
• [2–4 bullets] — The 2–3 most important things coming up. Focus on what's measurable or has a deadline.

RULES:
- Maximum 250 words total across all sections
- No jargon or unexplained acronyms (write for a VP, not an engineer)
- Include specific identifiers: Linear issue numbers, GitHub PR numbers, Notion page names
- "RISKS" section is not optional — if there are truly no risks, say "No material risks this week" (one line)
- Highlight anything that is TIME-SENSITIVE or BLOCKING another team's work
- Link each item to its source tool where relevant
- Write in complete sentences, not bullet fragments

INPUT DATA:
{work_data}

Generate the update now:"""

# ---------- Fallback prompt (when data sources are empty or fail) ----------
FALLBACK_PROMPT = """No data was collected from the connected tools this week.

Write a brief placeholder update that the recipient can edit:

HIGHLIGHTS
• No formal updates this week — team was focused on planning and internal alignment.

RISKS
• No material risks this week.

NEXT WEEK
• Expect a fuller update next week as new work begins.
"""

# ---------- Risk extraction prompt (extra pass for risk identification) ----------
RISK_EXTRACTION_PROMPT = """From the work items below, identify anything that represents a risk, blocker, or concern.

Look for:
- Items tagged with labels like: blocked, on-hold, needs-help, waiting-on
- Items with status: blocked, cancelled, wontfix
- Items with no assignee despite having a due date
- Any work item where the title or description mentions a dependency or blocker

Return a JSON list of risk items with this shape:
{{
  "risks": [
    {{
      "item_id": "string",
      "title": "string",
      "source": "string",
      "risk_description": "string (why this is a risk in 1 sentence)"
    }}
  ]
}}

If no risks found, return: {{"risks": []}}

INPUT DATA:
{work_data}
"""
