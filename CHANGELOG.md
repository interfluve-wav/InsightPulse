# Changelog

All notable changes to InsightPulse are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.3.0] — 2026-06-24

### Security
- **Bearer token required for the HTTP API** (except `/health`, `/ready`, `/`,
  `/index.html`, `/docs`, `/openapi.json`, `/redoc`). The token is read from
  `INSIGHTPULSE_API_TOKEN` at startup. If unset, the server auto-generates a
  32-byte secret, prints it to stdout with a `FIRST-RUN` banner, and uses it
  for that process. Set `INSIGHTPULSE_API_TOKEN` in your `.env` for a stable
  token across restarts.
- **New `insightpulse.redact` module** scrubs known credential formats and PII
  from any text we log, send, or persist. Wire-up: filtered sensitive Notion
  titles are redacted in logs, LLM error messages are scrubbed before logging,
  and the LLM's parsed output is scrubbed before being persisted to the state
  DB, emailed, or logged to Notion.

### Added — CLI
- **`insightpulse demo`** — zero-setup sample run. Shows a fully-rendered
  weekly update (subject, sources, body) using hard-coded sample data. No
  `.env`, no API keys, no network. This is the single biggest conversion
  lever in the README: visitors can try the product in 5 seconds.
- **`insightpulse init`** — interactive setup wizard. Live API validation
  for Groq, Fireworks, Mistral, Resend, Notion, Linear, GitHub, and Slack.
  Writes `.env` and generates an `INSIGHTPULSE_API_TOKEN`.
- **`insightpulse status`** — at-a-glance health: token, last run, state DB,
  doctor summary, next steps. Use it as your day-to-day "is it working?"
  check.
- **`insightpulse` (no args)** — smart default: shows a welcome banner and
  suggests `insightpulse demo` if unconfigured, else shows `status`.
- **`insightpulse console`** — ANSI color helpers (`banner`, `ok`, `fail`,
  `warn`, `info`, `section`, `dim`, `bold`), TTY-aware output, secret-input
  `prompt`, `confirm`, and `choose`.

### Added — Web UI
- **Single-page web UI at `/`** — vanilla JS, no build step. Run the
  pipeline, view history, inspect past runs, copy the generated email. Bearer
  token stored in `localStorage`. Defaults to last-week period. 2 new
  tests in `tests/test_api.py`.

### Added — Docs & Distribution
- README rewritten as a landing page: hero, "See it in 5 seconds", "Why
  InsightPulse?" table, comparison matrix (vs Status Hero, Friday.app,
  Weekdone, 15Five), install, quick start, CLI, HTTP API, three Mermaid
  architecture diagrams, source list, ICP scoring, docs links, MIT license,
  GitHub Sponsors CTA.
- **Real asciicast demo** at `docs/demo/demo.cast` (184 events, ~5.6s) and a
  macOS-styled SVG snapshot at `docs/demo/demo.svg` (~2.7kB, valid XML).
  Generator: `docs/demo/record.py` runs `insightpulse demo` for real and
  emits asciicast v2 JSONL. Renderer: `docs/demo/cast_to_svg.py` parses the
  cast and replays events at an arbitrary timestamp (stdlib only).
- GitHub repo metadata: `CODEOWNERS`, `dependabot.yml` (weekly pip + GH
  Actions, dev-deps grouped, major-bumps ignored for fastapi/pydantic/ruff),
  `FUNDING.yml` (3 tiers), `PULL_REQUEST_TEMPLATE.md`, 5 issue templates
  (bug, feature, docs, good first issue, config) with a chooser and blank-
  issues disabled, security redirect.
- `CODE_OF_CONDUCT.md` (Contributor Covenant v2.1).
- `Dockerfile` (multi-stage, non-root `insightpulse` user, exposes :8000,
  mounts `/data` for the state DB) and a `Makefile` with `help`, `test`,
  `lint`, `format`, `typecheck`, `doctor`, `run-dry`, `run-live`, `serve`,
  `docker-build/run/shell`.
- `docs/show-hn.md` — Show HN post draft (title, body, Q&A cheat sheet,
  posting checklist).

### Added — CI
- `.github/workflows/ci.yml` — ruff lint + format check + mypy (non-blocking)
  + pytest (Python 3.11 / 3.12) + web UI smoke test + pip-audit (non-blocking)
  + Docker build on `main`.
- `.github/workflows/release.yml` — tag-driven PyPI publish via trusted
  publishing + GitHub release with auto-generated notes.

### Changed
- `datetime.utcnow()` replaced with `datetime.now(UTC)` everywhere (Python
  3.12+ deprecation).
- Sensitive-title filter in the Notion source: added `key`, `connection
  string`, `endpoint url`, `webhook url` patterns; `2fa` and `otp` now use
  word boundaries so phrases like "2FA migration plan" no longer match.
- Configuration: `Config` fields now use `default_factory` so monkeypatched
  env vars in tests are respected (was a real bug — module-level constants
  were frozen at import time).
- Pipeline: `cli.cmd_run` and `api.run_pipeline_sync` both delegate to a new
  shared `insightpulse.pipeline.run_pipeline` function (~80 lines of
  duplication removed).
- Error messages in `data_aggregator` and `api` standardized to log the
  exception class name only (was sometimes echoing request bodies that may
  contain sensitive data).
- `insightpulse.api` `app.version` now imports from `insightpulse.version`
  (single source of truth — was hardcoded).
- Repo URL: origin moved from `interfluve-wav/Valeadator` to
  `interfluve-wav/InsightPulse`. README, CLI `--help`, and issue template
  URLs updated.

### Removed
- `gmail_client.send_update_email` (dead code; the CLI uses
  `SynthesizedUpdate.to_email()` directly).
- `llm_synthesizer._parse_dt` (orphaned function).
- `if __name__ == "__main__"` blocks in `data_aggregator` and
  `llm_synthesizer` (dead code).
- `docs/demo/recording.txt` (plain-text snapshot, superseded by
  `demo.cast` + `demo.svg`).

## [0.2.0] — 2026-06-17

### Added
- FastAPI HTTP service with 7 endpoints (`/health`, `/ready`, `POST /runs`,
  `GET /runs`, `GET /runs/{key}`, `GET /runs/{key}/update`,
  `POST /runs/{key}/resend`).
- SQLite state store with idempotency (`mark_started` / `mark_completed`).
- `insightpulse doctor` — env + per-API health checks.
- `insightpulse init-log` — create the Notion log database.
- `insightpulse history` — show past runs from the state store.
- `insightpulse serve` — start the FastAPI HTTP service.
- `INSIGHTPULSE_RISK_EXTRACTION=true` — opt-in dedicated risk-scanning LLM pass.
- Risk-extraction prompt (`RISK_EXTRACTION_PROMPT`).
- Rolling 14-day lookback for the Notion source.
- `insightpulse/--live-test` flag for safe end-to-end testing.
- Notion title-substring sensitive-content filter.
- New tests for state, doctor, and API (29 new tests).

### Changed
- Email format changed to a more human voice: sentence-case headers, greeting,
  em-dash bullets, sign-off, no "Generated by InsightPulse" footer.
- Synthesis prompt rewritten for a casual stakeholder voice; explicit anti-AI-tells
  list and anti-echoed-header hard rule.
- Sentence-case header detection in the LLM output parser.

## [0.1.0] — 2026-06-08

### Added
- Initial release: 5 source fetchers (Linear, GitHub, Notion, Stripe, Slack),
  3 LLM providers (Fireworks, Mistral, Groq), Resend + Gmail SMTP email send,
  Notion log.
- ICP lead scoring subcommand (`--score-leads`).
- n8n workflow JSON for scheduled execution.
