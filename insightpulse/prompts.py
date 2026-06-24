"""InsightPulse — LLM prompts."""

SYNTHESIS_PROMPT = """You're a senior PM writing a quick async update to your manager or a stakeholder. Keep it short, casual, and concrete. Sound like a person, not a status report.

Output the update in this shape (use sentence-case headers, vary the wording if you want, but keep the three beats):

[One opening sentence — set the tone of the week. "Quiet week.", "Big shipping week.", "Slow week on engineering, GTM is cooking.", "We shipped the rewrite.", etc. Don't be a robot about it.]

What shipped
[2–4 short bullets. Concrete things that moved forward — feature names, PR numbers, MRR changes, issue IDs. Active voice. "Shipped X" not "X was shipped".]

What's at risk
[0–3 bullets, OR omit the section entirely. Only include it if there is a real blocker or concern. If you include it, name the blocker specifically. NEVER write "no material risks" or "no risks this week" filler — just skip the section.]

What's next
[2–3 short bullets. The most important things coming up. Measurable or deadline-y. "Ship X by Friday", "Close out Y", "Kick off Z on Monday".]

Voice rules:
- First person plural: "we shipped", "we closed", "we're blocked on". Not "the team has shipped".
- Plain text only. No markdown links, no [text](url), no **bold**, no #headers. Just sentences and dashes.
- Do NOT repeat a section header as a bullet. Under "What shipped" write only the shipped things, not the words "What shipped" again.
- No AI tells. Never use: "comprehensive", "leverage", "streamline", "explore opportunities", "enhance collaboration", "delve into", "circle back", "touch base", "synergy", "robust", "holistic", "ecosystem", "in order to".
- If something is a number, give the number. "12 issues closed" not "many issues". If you don't have a number, don't make one up.
- If the work wasn't exciting, say so plainly. "Slow week, mostly planning." is fine.
- Specific names beat generalities. "Merged PR #142" beats "merged a pull request".
- 180 words MAX across the whole update. If you're over, cut.
- No closing line like "Let me know if you have questions" or "Happy to discuss". Just end after the last section.

If a "PRE-EXTRACTED RISKS" block is present, those items MUST go in the "What's at risk" section. Do NOT include them under "What shipped" or "What's next". They are the risks, full stop. If a pre-extracted risk is genuinely a "shipped" thing, omit it from "What shipped" — don't double-count.

HARD RULE for pre-extracted risks: if the input contains a "PRE-EXTRACTED RISKS" block, the "What's at risk" section is REQUIRED. Reproduce the pre-extracted risks as plain bullets in that section, one per line, paraphrased slightly so they read like a human wrote them. Do not invent new risks; do not drop any. Example:

Input block:
  - [Notion Untitled] Untitled — No assignee despite having a due date
  - [Notion Resume Tips] Resume Tips — No assignee despite having a due date

Output section:
What's at risk
  — Three Notion pages (Resume Tips, Reading List, Untitled) have due dates but no owner. Needs assignment by Friday.

Always do this when a PRE-EXTRACTED RISKS block is present.

INPUT DATA:
{work_data}
{extracted_risks}

Write the update now:"""

# ---------- Fallback prompt (when data sources are empty or fail) ----------
FALLBACK_PROMPT = """No data was collected from the connected tools this week.

Write a brief placeholder update that the recipient can edit:

Quiet week on the data side — nothing came through from the tools.

What shipped
  — No formal updates this week. Heads down on planning.

What's next
  — Expect a fuller update next week as new work begins.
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
