"""InsightPulse — data models."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from datetime import datetime


@dataclass
class WorkItem:
    """A single unit of work from any source."""

    id: str
    title: str
    source: str  # "linear", "github", "notion"
    url: str
    status: str
    completed_at: datetime | None = None
    assignee: str | None = None
    labels: list[str] = field(default_factory=list)
    extra: dict = field(default_factory=dict)


@dataclass
class TeamMetrics:
    """Aggregated metrics for the week."""

    source: str
    period_start: datetime
    period_end: datetime
    items_completed: int = 0
    items_in_progress: int = 0
    items_blocked: int = 0
    notable_items: list[WorkItem] = field(default_factory=list)
    summary: str = ""


@dataclass
class AggregatedData:
    """All data gathered from all sources for a given period."""

    period_start: datetime
    period_end: datetime
    generated_at: datetime = field(default_factory=datetime.now)
    sources: dict[str, TeamMetrics] = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "generated_at": self.generated_at.isoformat(),
            "period_start": self.period_start.isoformat(),
            "period_end": self.period_end.isoformat(),
            "sources": {
                name: {
                    "items_completed": m.items_completed,
                    "items_in_progress": m.items_in_progress,
                    "items_blocked": m.items_blocked,
                    "summary": m.summary,
                    "notable_items": [
                        {
                            "id": w.id,
                            "title": w.title,
                            "source": w.source,
                            "url": w.url,
                            "status": w.status,
                            "assignee": w.assignee,
                            "labels": w.labels,
                            "completed_at": w.completed_at.isoformat() if w.completed_at else None,
                            **w.extra,
                        }
                        for w in m.notable_items
                    ],
                }
                for name, m in self.sources.items()
            },
        }


# Phrases the LLM uses to fill the "risks" section when there is nothing real to
# say. We drop the section entirely when the model only wrote filler.
_RISK_FILLER_PHRASES = (
    "no material risks",
    "no risks",
    "no blockers",
    "nothing significant",
    "no concerns",
    "all clear",
    "n/a",
)


def _real_risks(risks: list[str]) -> list[str]:
    return [r for r in risks if not any(p in r.lower() for p in _RISK_FILLER_PHRASES)]


@dataclass
class SynthesizedUpdate:
    """LLM-generated structured update."""

    highlights: list[str]
    risks: list[str]
    next_week: list[str]
    raw_email_body: str

    def to_email(
        self,
        subject_prefix: str = "Update from the team",
        week_of: str = "",
        greeting: str | None = None,
        sign_off: str | None = None,
        sender_name: str | None = None,
    ) -> tuple[str, str]:
        """Render the update as a human-sounding plain-text email.

        Sections are sentence-case (not ALL CAPS), the risks section is dropped
        if it only contains filler, and there's no automation footer.
        """
        # Pull personalization from env if not passed
        sender_name = sender_name or os.getenv("INSIGHTPULSE_SENDER_NAME", "the team")
        greeting = greeting or os.getenv("INSIGHTPULSE_GREETING", "Hi,")
        sign_off = sign_off or os.getenv("INSIGHTPULSE_SIGN_OFF") or f"— {sender_name}"

        # Subject — use the actual period end (the Friday of "this week") if no explicit week_of
        if not week_of:
            week_of = self._default_week_of()
        subject = f"{subject_prefix} — week of {week_of}"

        # Real (non-filler) risks
        real_risks = _real_risks(self.risks)

        # Build the body
        lines: list[str] = []

        # Greeting + opening beat (the first highlight doubles as the opening line)
        if self.highlights:
            lines.append(greeting)
            lines.append("")
            lines.append(self.highlights[0])
            lines.append("")
            shipped = self.highlights[1:]
        else:
            lines.append(greeting)
            lines.append("")
            lines.append("Quiet week on the data side — nothing came through from the tools.")
            lines.append("")
            shipped = []

        if shipped:
            lines.append("What shipped")
            for h in shipped:
                lines.append(f"  — {h}")
            lines.append("")

        if real_risks:
            lines.append("What's at risk")
            for r in real_risks:
                lines.append(f"  — {r}")
            lines.append("")

        if self.next_week:
            lines.append("What's next")
            for n in self.next_week:
                lines.append(f"  — {n}")
            lines.append("")

        lines.append(sign_off)

        return subject, "\n".join(lines).rstrip()

    @staticmethod
    def _default_week_of() -> str:
        """Best-effort: use the period_start (Monday) of the current week."""
        from insightpulse.config import get_week_range

        try:
            start, _ = get_week_range()
            return start.strftime("%b %-d")
        except Exception:
            return datetime.now().strftime("%b %-d")
