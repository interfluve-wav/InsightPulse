"""Tests for llm_synthesizer — the parser, risk pre-extraction, and output scrubbing."""

from __future__ import annotations

import json
from unittest.mock import patch

# ============================================================
# _parse_synthesis — section header detection
# ============================================================


def test_parse_synthesis_handles_all_caps_headers():
    from insightpulse.llm_synthesizer import _parse_synthesis

    raw = """HIGHLIGHTS
• Shipped the rewrite
• Closed 12 issues

RISKS
• Auth refactor blocked

NEXT WEEK
• Ship the pricing page
"""
    out = _parse_synthesis(raw, has_real_data=True)
    assert out.highlights == ["Shipped the rewrite", "Closed 12 issues"]
    assert out.risks == ["Auth refactor blocked"]
    assert out.next_week == ["Ship the pricing page"]


def test_parse_synthesis_handles_sentence_case_headers():
    from insightpulse.llm_synthesizer import _parse_synthesis

    # Realistic LLM output: the model never produces a sign-off line — the
    # formatter (to_email) adds it. So we test the parser with output that
    # stops at the last bullet.
    raw = """Hi,

Slow week, mostly planning.

What shipped
  — Shipped the rewrite
  — Closed 12 issues

What's at risk
  — Auth refactor blocked

What's next
  — Ship the pricing page
"""
    out = _parse_synthesis(raw, has_real_data=True)
    # First highlight is the opening line
    assert out.highlights[0] == "Slow week, mostly planning."
    assert out.highlights[1:] == ["Shipped the rewrite", "Closed 12 issues"]
    assert out.risks == ["Auth refactor blocked"]
    assert out.next_week == ["Ship the pricing page"]


def test_parse_synthesis_drops_echoed_header_bullet():
    """Regression: the LLM used to echo 'What shipped' as a bullet inside the
    highlights section. The parser should drop any line that exactly matches
    a known header (after bullet-prefix stripping)."""
    from insightpulse.llm_synthesizer import _parse_synthesis

    raw = """What shipped
  — What shipped
  — Shipped the rewrite
  — Closed 12 issues

What's next
  — Ship the pricing page
"""
    out = _parse_synthesis(raw, has_real_data=True)
    # "What shipped" is not in the highlights list
    assert "What shipped" not in out.highlights
    # Real bullets are present
    assert "Shipped the rewrite" in out.highlights
    assert "Closed 12 issues" in out.highlights


# ============================================================
# pre_extract_risks — JSON parsing tolerance
# ============================================================


def test_pre_extract_risks_parses_strict_json(monkeypatch):
    from insightpulse import llm_synthesizer

    monkeypatch.setenv("GROQ_API_KEY", "gsk_test_key")
    config = llm_synthesizer.load_config()
    config.groq_api_key = "gsk_test_key"

    # Patch the LLM call to return strict JSON.
    fake_response = {
        "choices": [
            {
                "message": {
                    "content": json.dumps(
                        {
                            "risks": [
                                {
                                    "item_id": "TEST-1",
                                    "title": "Auth refactor",
                                    "source": "linear",
                                    "risk_description": "Blocked on infra review",
                                }
                            ]
                        }
                    )
                }
            }
        ]
    }

    class FakeResp:
        status_code = 200

        def raise_for_status(self):
            pass

        def json(self):
            return fake_response

    with patch("insightpulse.llm_synthesizer.requests.post", return_value=FakeResp()):
        risks = llm_synthesizer.pre_extract_risks(
            data=__import__("insightpulse").models.AggregatedData(
                period_start=__import__("datetime").datetime(2026, 6, 22),
                period_end=__import__("datetime").datetime(2026, 6, 28, 23, 59, 59),
                sources={},
            ),
            config=config,
        )

    assert len(risks) == 1
    assert risks[0]["item_id"] == "TEST-1"
    assert risks[0]["risk_description"] == "Blocked on infra review"


def test_pre_extract_risks_tolerates_prose_wrapped_json(monkeypatch):
    from datetime import datetime

    from insightpulse import llm_synthesizer
    from insightpulse.models import AggregatedData

    monkeypatch.setenv("GROQ_API_KEY", "gsk_test_key")
    config = llm_synthesizer.load_config()
    config.groq_api_key = "gsk_test_key"

    # LLM wraps JSON in markdown fences + a sentence before/after.
    raw_text = (
        "Here are the risks I identified:\n\n"
        "```json\n"
        + json.dumps(
            {
                "risks": [
                    {
                        "item_id": "TEST-2",
                        "title": "Stale PR",
                        "source": "github",
                        "risk_description": "No reviewer assigned",
                    }
                ]
            }
        )
        + "\n```\n"
        "Hope that helps."
    )
    fake_response = {"choices": [{"message": {"content": raw_text}}]}

    class FakeResp:
        status_code = 200

        def raise_for_status(self):
            pass

        def json(self):
            return fake_response

    with patch("insightpulse.llm_synthesizer.requests.post", return_value=FakeResp()):
        risks = llm_synthesizer.pre_extract_risks(
            data=AggregatedData(
                period_start=datetime(2026, 6, 22),
                period_end=datetime(2026, 6, 28, 23, 59, 59),
                sources={},
            ),
            config=config,
        )

    assert len(risks) == 1
    assert risks[0]["title"] == "Stale PR"
