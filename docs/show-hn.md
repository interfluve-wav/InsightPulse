# Show HN: InsightPulse — Stop writing Friday status emails

**Title:**

> Show HN: InsightPulse – Open-source weekly stakeholder updates from your tools

---

**Post:**

Hi HN,

I kept losing 2-3 hours every Friday writing a status email — copy-paste from Linear, scroll through GitHub PRs, check Notion for what changed, try to remember what *I* shipped. Half the time I forgot things.

So I built **InsightPulse** — a small open-source pipeline that does the boring part: pulls a week of work from your tools, has an LLM write a structured email in your voice, sends it, and logs the result as a Notion sub-page. The whole thing runs in ~30 seconds.

GitHub: https://github.com/interfluve-wav/insightpulse (MIT)

**The flow:**

```
Linear / GitHub / Notion / Stripe / Slack
        ↓ (HTTP fetches)
   data_aggregator.py   ←   redaction layer (secrets, tokens, API keys)
        ↓
   llm_synthesizer.py   ←   your pick: Groq (free), Fireworks, Mistral
        ↓
   gmail_client.py      ←   Resend (preferred) or Gmail SMTP
        ↓
   notion_logger.py     ←   weekly sub-page, parent = your log database
```

**What's actually interesting:**

1. **`insightpulse demo` works with zero setup.** No `.env`, no API keys, no network. It runs on hard-coded sample data so you can see what a real output looks like in 5 seconds. This was the highest-leverage feature — I can't tell you how many tools I bounced off because the "first run" required configuring 5 things before I knew if the tool was any good.

2. **Risk injection is explicit.** Before the LLM call, the aggregator scans titles for patterns like `key`, `connection string`, `webhook url`, `2fa`, `otp`, and forces a dedicated "At risk" section in the prompt. The output is structured as *Shipped / At risk / Next* — not a free-form essay.

3. **Redaction is at the boundary, not in the prompt.** The aggregator strips bearer tokens, API keys, and sensitive titles *before* anything hits the LLM. I tested this against a sloppy commit message I once wrote that contained a Stripe live key — caught it.

4. **Token-based API + auto-generated bearer.** `insightpulse serve` runs a FastAPI server. If `INSIGHTPULSE_API_TOKEN` is unset, it auto-generates a 32-byte secret and prints it loudly to stdout (with a banner saying "FIRST-RUN: temporary token"). The web UI is a single static HTML file with `localStorage` token storage — no React build step.

5. **The pipeline is shared between CLI and HTTP.** `insightpulse run` and `POST /runs` both call the same `pipeline.run_pipeline()`. No duplicated logic, no CLI-vs-server drift.

**What I want to be upfront about:**

- This is a v0.2.0. The integration list is fixed (Linear, GitHub, Notion, Stripe, Slack, Resend/Gmail). Adding a new source is ~50 lines: one function in `data_aggregator.py` that returns `list[SourceItem]`.
- The LLM prompt is opinionated. I have a `tier` field on each source so the prompt knows which items are "shipped" vs "in-progress" vs "noise". If you want a different structure, you edit one prompt.
- It's CLI-first. The web UI exists and works, but it's intentionally minimal — run history, period picker, copy-ready output. There's no in-browser editor for the LLM prompt (yet).

**Why open source, not SaaS:**

I tried Status Hero, Friday.app, and Weekdone. They all worked, but they were $8-15/seat/month for software that does ~5 HTTP fetches and a templated email. I wanted to own my data and not pay per seat. So I wrote the thing I'd pay for.

MIT licensed. No telemetry, no analytics, no "contact us for pricing". If it works for you, the README has a GitHub Sponsors link. If it doesn't, file an issue and I'll look at it.

**Tech stack** (for the curious): Python 3.11+, FastAPI, sqlite (state), httpx (fetchers), pydantic-settings, ruff for lint+format, GitHub Actions for CI, multi-stage Docker, and `pyproject.toml`-based install. The "demo" is a 5.6s asciicast (real recording, not a GIF) → SVG via a tiny custom renderer in `docs/demo/cast_to_svg.py` (no SVG dependencies, just stdlib + xml).

Happy to answer anything — the LLM prompt design, the redaction approach, the asciicast-to-SVG hack, the "why a Friday email" rationale, whatever.

---

**Reply likely questions (cheat sheet for me):**

- **Q: How does the redaction work?**
  A: Regex + a small blocklist of words that often appear next to secrets (`key`, `token`, `bearer`, `connection string`, `2fa`, `otp`, `webhook url`, `endpoint url`). 31 unit tests in `test_redact.py`. Boundary, not in-prompt — anything that hits the LLM has already been redacted.

- **Q: Why Groq?**
  A: Free tier, 14k tokens/min, fast. Easy to swap to Fireworks or Mistral via `LLM_PROVIDER=`. The LLM call is one function, ~30 lines per provider.

- **Q: Does it actually understand what "shipped this week" means?**
  A: It uses the date range you give it (default: last 7 days, ending today). For each source there's a `date_field` config — Linear `completedAt`, GitHub `mergedAt`, Notion `last_edited_time`, Stripe `created`, etc. You tell it once.

- **Q: Can I use it for something other than weekly updates?**
  A: Yes — change the period in `Config.period_days` (or pass `--days 30`). A monthly board update is the same flow. So is a "today's standup" run (days=1).

- **Q: Is the auto-generated token a security issue?**
  A: It's printed to stdout once. If you don't capture it, you have to restart. The reason I did it: the original "refuses to start without a token" was a worse UX cliff — users would just give up. I picked the lesser evil. For production, set `INSIGHTPULSE_API_TOKEN` in your env.

- **Q: What's the next feature?**
  A: A "personalize" command that reads 3-5 past emails you wrote and tunes the LLM prompt to your voice. Currently you write a tone description in the config; this would automate that.

---

**Posting checklist:**

- [ ] Replace `github.com/interfluve-wav/insightpulse` with the real URL
- [ ] Update the GitHub Sponsors link in the badge
- [ ] Cross-post to: r/Python, r/selfhosted, r/opensource, Hacker News
- [ ] Pin a comment in the repo: "Show HN discussion → [link]"
- [ ] Don't post Friday evening US time (lowest visibility)
