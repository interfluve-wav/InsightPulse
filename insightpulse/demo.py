"""InsightPulse — demo mode.

``insightpulse demo`` runs the full pipeline against fake sample data so a
new user can see what the tool does in <5 seconds with zero setup. This is
the single biggest conversion lever in the README — visitors can try the
product without configuring Linear/GitHub/Notion/Groq/Resend first.

The demo:
  1. Uses a bundled sample dataset (3 Linear issues, 2 GitHub PRs, 4 Notion
     pages, 1 Stripe subscription)
  2. Skips the LLM call (we have a pre-rendered sample email) so the demo
     works offline and with no API keys
  3. Prints the rendered email to stdout
  4. Optionally records the demo to the state store so ``insightpulse history``
     shows it
"""

from __future__ import annotations

import logging
from typing import Any

from insightpulse import console

logger = logging.getLogger(__name__)


# ============================================================
# Sample dataset — covers the 5 source fetchers
# ============================================================

SAMPLE_DATA: dict[str, list[dict[str, Any]]] = {
    "linear": [
        {
            "id": "ENG-142",
            "title": "Ship the new dashboard layout",
            "status": "Done",
            "assignee": "alice",
            "labels": ["feature", "frontend"],
            "url": "https://linear.app/yourteam/issue/ENG-142",
        },
        {
            "id": "ENG-156",
            "title": "Fix auth race condition",
            "status": "Done",
            "assignee": "bob",
            "labels": ["bug", "backend"],
            "url": "https://linear.app/yourteam/issue/ENG-156",
        },
        {
            "id": "ENG-161",
            "title": "Migrate billing to Stripe v2",
            "status": "In Progress",
            "assignee": "carol",
            "labels": ["backend", "billing"],
            "url": "https://linear.app/yourteam/issue/ENG-161",
        },
    ],
    "github": [
        {
            "id": "#482",
            "title": "Refactor auth middleware",
            "status": "Merged",
            "assignee": "bob",
            "labels": ["backend"],
            "url": "https://github.com/yourorg/yourrepo/pull/482",
        },
        {
            "id": "#491",
            "title": "Add Sentry error tracking",
            "status": "Merged",
            "assignee": "dave",
            "labels": ["infra"],
            "url": "https://github.com/yourorg/yourrepo/pull/491",
        },
    ],
    "notion": [
        {
            "id": "weekly-review-2026-06-15",
            "title": "Week of June 15 — Q2 retrospective",
            "status": "Updated",
            "url": "https://www.notion.so/yourteam/weekly-review-2026-06-15",
        },
        {
            "id": "runbook-oncall",
            "title": "On-call runbook",
            "status": "Updated",
            "url": "https://www.notion.so/yourteam/runbook-oncall",
        },
        {
            "id": "postmortem-2026-06-10",
            "title": "Postmortem: 2026-06-10 auth outage",
            "status": "Updated",
            "url": "https://www.notion.so/yourteam/postmortem-2026-06-10",
        },
        {
            "id": "roadmap-h2",
            "title": "H2 2026 roadmap",
            "status": "Updated",
            "url": "https://www.notion.so/yourteam/roadmap-h2",
        },
    ],
    "stripe": {
        "mrr": 18420,
        "new_customers_this_week": 7,
    },
}


# ============================================================
# Pre-rendered sample email — what the LLM would write given
# the sample data above. This is the "magic" the visitor sees.
# ============================================================

SAMPLE_SUBJECT = "Update from the team — week of Jun 22"
SAMPLE_BODY = """Hi,

Solid shipping week. Big feature out the door, two PRs merged, and we finished the Q2 retro writeup.

What shipped
  — Shipped the new dashboard layout (ENG-142)
  — Fixed the auth race condition that's been biting us for weeks (ENG-156)
  — Merged the auth middleware refactor (#482) and Sentry error tracking (#491)
  — Updated the Q2 retrospective + on-call runbook + H2 roadmap in Notion

What's at risk
  — Billing migration to Stripe v2 is still in progress (ENG-161) — needs another sprint.

What's next
  — Wrap the Stripe v2 migration by end of next week
  — Postmortem from the June 10 auth outage is written, needs review from the team
  — Kick off the H2 roadmap items in planning

— the team
"""


# ============================================================
# Demo command
# ============================================================


def cmd_demo(record: bool = False) -> int:
    """Run the pipeline against fake sample data — no setup required."""
    print(console.banner("InsightPulse — demo", width=72))
    print()
    print(f"  {console.dim('No API keys, no setup, no network calls.')}")
    print(f"  {console.dim('Showing you what a real run looks like.')}")
    print()

    # Show the source counts so the visitor sees what the pipeline pulled
    print(console.section("Sources"))
    counts: list[tuple[str, int, str]] = [
        ("Linear", len(SAMPLE_DATA["linear"]), "issues completed this week"),
        ("GitHub", len(SAMPLE_DATA["github"]), "PRs merged this week"),
        ("Notion", len(SAMPLE_DATA["notion"]), "pages updated this week"),
        (
            "Stripe",
            1,
            f"new customer ({SAMPLE_DATA['stripe']['new_customers_this_week']}) · MRR ${SAMPLE_DATA['stripe']['mrr']:,}",
        ),
    ]
    for name, count, detail in counts:
        print(f"  {console.cyan(name + ':'):<10}  {count:>3}  {console.dim(detail)}")
    print()

    # Show the rendered email
    print(console.section("Generated update"))
    print()
    print(f"  {console.bold('Subject:')}  {SAMPLE_SUBJECT}")
    print()
    for line in SAMPLE_BODY.splitlines():
        if not line:
            print()
        elif line.startswith(("What ", "— ")):
            print(f"  {console.cyan(line)}")
        elif line.startswith("  —"):
            print(f"  {console.dim(line)}")
        else:
            print(f"  {line}")
    print()

    # Optionally record to the state store
    if record:
        try:
            from insightpulse import state

            state.init_db()
            state.upsert_run(
                "demo",
                started_at="2026-06-22T10:00:00",
                completed_at="2026-06-22T10:00:01",
                subject=SAMPLE_SUBJECT,
                body=SAMPLE_BODY,
                highlights=[
                    "Shipped the new dashboard layout",
                    "Fixed the auth race condition",
                    "Merged auth middleware refactor and Sentry tracking",
                    "Updated Q2 retro + on-call runbook + H2 roadmap",
                ],
                risks=["Stripe v2 migration still in progress"],
                next_week=[
                    "Wrap Stripe v2 migration",
                    "Postmortem review",
                    "Kick off H2 roadmap",
                ],
                sources=["linear", "github", "notion", "stripe"],
                email_status="demo",
            )
            print(console.ok("Recorded to state store. Run `insightpulse history` to see it."))
        except Exception as exc:
            logger.debug("Demo record failed: %s", exc)
    else:
        print(console.dim("  (Pass --record to save this demo run to the state store)"))

    print()
    print(console.section("Next steps"))
    print(
        f"  {console.cyan('insightpulse init')}           — run the setup wizard to use real data"
    )
    print(f"  {console.cyan('insightpulse status')}         — check your current config + last run")
    print(f"  {console.cyan('insightpulse doctor')}         — verify all API connections")
    print()
    print(f"  {console.dim('See the README for the full feature list and CLI reference.')}")
    print()
    return 0


__all__ = ["cmd_demo"]
