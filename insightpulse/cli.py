"""
InsightPulse CLI

Subcommands:
  run            Full pipeline: aggregate → synthesize → send email → log to Notion
    --dry-run    Aggregate + synthesize only (no email, no Notion log)
    --live-test  Mark artefacts with [TEST] for easy cleanup
  doctor         Validate env + probe each configured API
  init-log       Create the Notion log database under NOTION_LOG_PAGE_ID
  history        Show past runs from the state store
  serve          Start the FastAPI HTTP service (default port 8000)
  version        Print version and exit

Note: ICP lead scoring (`insightpulse score-leads <csv>`) has been moved
to a separate package — `pip install leadpulse`. See
https://github.com/interfluve-wav/LeadPulse.

Usage examples:
  insightpulse                     # full live pipeline
  insightpulse run --dry-run       # aggregate + synthesize only
  insightpulse run --live-test     # full pipeline, [TEST] markers
  insightpulse doctor
  insightpulse init-log
  insightpulse history --limit 10
  insightpulse serve --port 8000
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
from pathlib import Path

from insightpulse import console
from insightpulse.version import __version__

logger = logging.getLogger(__name__)


# ============================================================
# Full pipeline
# ============================================================


def _risk_extraction_enabled() -> bool:
    import os

    val = os.getenv("INSIGHTPULSE_RISK_EXTRACTION", "false").strip().lower()
    return val in ("1", "true", "yes", "on")


def _format_extracted_risks(risks: list[dict]) -> str:
    """Render the risk-extraction pre-pass output as a prompt block."""
    if not risks:
        return ""
    lines = ["\n\nPRE-EXTRACTED RISKS (from a dedicated risk-scanning pass):"]
    for r in risks:
        title = r.get("title", "")
        desc = r.get("risk_description", "")
        src = r.get("source", "")
        iid = r.get("item_id", "")
        lines.append(f"- [{src} {iid}] {title} — {desc}")
    return "\n".join(lines)


def cmd_run(
    dry_run: bool = False,
    live_test: bool = False,
    greeting: str | None = None,
    sign_off: str | None = None,
    sender_name: str | None = None,
) -> bool:
    """Run the full InsightPulse pipeline.

    Delegates to :func:`insightpulse.pipeline.run_pipeline` for the actual work;
    this function only handles the CLI-side progress prints.
    """
    from insightpulse.pipeline import run_pipeline

    print("🔍 Aggregating data from configured sources...")
    result = run_pipeline(
        dry_run=dry_run,
        live_test=live_test,
        greeting=greeting,
        sign_off=sign_off,
        sender_name=sender_name,
    )

    source_names = result.get("sources") or []
    print(f"   Sources active: {source_names or 'None'}")

    if "error" in result and not source_names:
        print(f"⚠️  {result['error']}")
        return True

    subject = result.get("subject", "")
    body = result.get("body", "")
    if body:
        print(f"\n📬 Generated update:\nSubject: {subject}\n\n{body}\n")

    if dry_run:
        print("✅ Dry run — email and Notion steps skipped")
        return True

    if result.get("email_sent"):
        print("📧 Email sent ✓")
    else:
        print("📧 Email failed — check credentials and .env config")

    if result.get("log_page_id"):
        print(f"📓 Notion page created ✓  (id: {result['log_page_id']})")
    else:
        print("📓 Notion log skipped — check NOTION_LOG_PAGE_ID in .env")

    if "error" in result:
        print(f"\n❌ Pipeline error: {result['error']}")
        return False

    return result.get("email_sent", False)


# ============================================================
# doctor / init-log / history / serve / version
# ============================================================


def cmd_doctor(as_json: bool = False) -> bool:
    """Run health checks against env + each configured API. Exit 0 if no errors."""
    from insightpulse.config import load_config
    from insightpulse.doctor import format_doctor_results, run_doctor

    config = load_config()
    results = run_doctor(config)

    if as_json:
        print(json.dumps(results, indent=2))
    else:
        print(format_doctor_results(results))

    return results["summary"]["error"] == 0


def cmd_init_log(parent_page_id: str | None = None) -> bool:
    """Create a Notion log database under the configured parent page."""
    from insightpulse.notion_logger import create_log_database_cli

    db_id = create_log_database_cli(parent_page_id=parent_page_id)
    return db_id is not None


def cmd_history(limit: int = 20, as_json: bool = False) -> bool:
    """Show past runs from the state store."""
    try:
        from insightpulse import state as state_store
    except ImportError:
        print("⚠️  State store unavailable. Run `pip install -e .` to enable.")
        return False

    state_store.init_db()
    runs = state_store.list_runs(limit=limit)

    if as_json:
        print(json.dumps(runs, indent=2))
        return True

    if not runs:
        print("No runs yet. Run `insightpulse run` to create one.")
        return True

    print(f"{'PERIOD':<12} {'STARTED':<20} {'EMAIL':<8} {'NOTION':<8} SUBJECT")
    print("-" * 90)
    for r in runs:
        subject = (r.get("subject") or "")[:50]
        email = r.get("email_status") or "—"
        notion = "✓" if r.get("log_page_id") else "—"
        started = r.get("started_at") or "—"
        if started and "T" in started:
            started = started.replace("T", " ")[:19]
        print(f"{r.get('period_key', '?'):<12} {started:<20} {email:<8} {notion:<8} {subject}")
    return True


def cmd_serve(host: str = "0.0.0.0", port: int = 8000, reload: bool = False) -> None:
    """Start the FastAPI HTTP service."""
    try:
        import uvicorn
    except ImportError:
        print(console.warn("uvicorn not installed. Run: pip install 'insightpulse'"))
        sys.exit(1)

    print(console.banner(f"InsightPulse — API + web UI on http://{host}:{port}"))
    print(f"  {console.cyan('GET  /')}           — web UI (open)")
    print(f"  {console.cyan('GET  /health')}     — liveness probe (open)")
    print(f"  {console.cyan('GET  /ready')}      — doctor readiness (open)")
    print(f"  {console.cyan('GET  /docs')}       — OpenAPI / Swagger UI (open)")
    print(f"  {console.cyan('POST /runs')}       — trigger a run (bearer required)")
    print(f"  {console.cyan('GET  /runs')}       — history (bearer required)")
    if not os.getenv("INSIGHTPULSE_API_TOKEN"):
        print()
        print(console.warn("INSIGHTPULSE_API_TOKEN is not set in env — a temporary token"))
        print(console.warn("will be auto-generated and printed by the API process above."))
        print(console.warn("Set it in your .env for a permanent token across restarts."))
    print()
    uvicorn.run("insightpulse.api:app", host=host, port=port, reload=reload)


def cmd_status(as_json: bool = False) -> bool:
    """Show at-a-glance: token, last run, state DB, doctor summary, next steps."""
    from insightpulse import console as _c
    from insightpulse import state as state_store
    from insightpulse.config import load_config
    from insightpulse.doctor import run_doctor

    config = load_config()
    has_token = bool(os.getenv("INSIGHTPULSE_API_TOKEN"))
    has_env = Path(".env").exists()
    last_runs: list[dict] = []
    db_path: Path | None = None
    db_exists = False
    try:
        state_store.init_db()
        db_path = state_store.get_state_path()
        db_exists = db_path.exists()
        last_runs = state_store.list_runs(limit=1)
    except Exception as exc:
        logger.debug("State store unavailable: %s", exc)

    if as_json:
        print(
            json.dumps(
                {
                    "version": __version__,
                    "env_file": has_env,
                    "api_token_configured": has_token,
                    "state_db_path": str(db_path) if db_path else None,
                    "state_db_exists": db_exists,
                    "last_run": last_runs[0] if last_runs else None,
                    "llm_provider": config.llm_provider,
                    "llm_model": config.llm_model,
                    "email_recipients": config.email_recipients,
                },
                indent=2,
                default=str,
            )
        )
        return True

    print(_c.banner(f"InsightPulse v{__version__}", width=72))
    print()

    # Token
    if has_token:
        print(f"  {_c.bold('API token:')}  {_c.green('configured')}  (INSIGHTPULSE_API_TOKEN)")
    else:
        print(
            f"  {_c.bold('API token:')}  {_c.yellow('not set')}  — auto-generates on `insightpulse serve`"
        )
    print(f"  {_c.bold('.env file:')}  {_c.green('present') if has_env else _c.yellow('missing')}")
    if db_path:
        size = f"{db_path.stat().st_size:,}B" if db_exists else "not created yet"
        print(f"  {_c.bold('State DB:')}   {db_path}  ({size})")
    print(f"  {_c.bold('LLM:')}         {config.llm_provider} / {config.llm_model}")
    recipients = ", ".join(config.email_recipients) if config.email_recipients else _c.dim("(none)")
    print(f"  {_c.bold('Recipients:')}  {recipients}")
    print()

    # Last run
    if last_runs:
        r = last_runs[0]
        print(_c.section("Last run"))
        status = r.get("email_status") or "—"
        started = (r.get("started_at") or "—")[:19].replace("T", " ")
        notion = "✓" if r.get("log_page_id") else "—"
        print(f"  {_c.bold('Period:')}   {r.get('period_key')}")
        print(f"  {_c.bold('Started:')}  {started}")
        print(
            f"  {_c.bold('Email:')}    {_c.green(status) if status == 'sent' else _c.yellow(status)}"
        )
        print(f"  {_c.bold('Notion:')}   {notion}")
        subj = (r.get("subject") or "—")[:70]
        print(f"  {_c.bold('Subject:')}  {subj}")
    else:
        print(_c.section("No runs yet"))
    print()

    # Doctor
    print(_c.section("Health check"))
    try:
        results = run_doctor(config)
        s = results["summary"]
        for status, count in s.items():
            color = {"ok": _c.green, "error": _c.red, "warning": _c.yellow, "skipped": _c.gray}[
                status
            ]
            print(f"  {color(f'{count:3d}')}  {status}")
    except Exception as exc:
        print(f"  {_c.fail(str(exc))}")
    print()

    # Next steps
    print(_c.section("Next steps"))
    if not has_env:
        print(f"  {_c.cyan('insightpulse init')}           — run the setup wizard")
    if not last_runs:
        print(f"  {_c.cyan('insightpulse doctor')}          — verify configuration")
        print(f"  {_c.cyan('insightpulse run --dry-run')}  — synthesize your first update")
    else:
        print(f"  {_c.cyan('insightpulse')}                 — generate a new update")
        print(f"  {_c.cyan('insightpulse history')}         — see past runs")
    print(f"  {_c.cyan('insightpulse serve')}           — start the web UI")
    print()
    return True


def cmd_version() -> None:
    print(f"insightpulse {__version__}")


# ============================================================
# argparse wiring
# ============================================================


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="insightpulse",
        description=(
            "InsightPulse — automated stakeholder update pipeline.\n"
            "\n"
            "Quick start: `insightpulse init` (interactive setup) → `insightpulse run`.\n"
            "No setup yet? `insightpulse status` to see what's needed."
        ),
        epilog=(
            "Examples:\n"
            "  insightpulse demo                # see it work — no setup, no API keys\n"
            "  insightpulse init                # interactive setup wizard\n"
            "  insightpulse status              # at-a-glance config + last run\n"
            "  insightpulse doctor              # verify all API connections\n"
            "  insightpulse run --dry-run       # synthesize without sending\n"
            "  insightpulse run --live-test     # full pipeline, [TEST] markers\n"
            "  insightpulse run --greeting='Hey team,' --sign-off='— alex'\n"
            "  insightpulse history --limit 5   # see last 5 runs\n"
            "  insightpulse serve --port 9000   # start the web UI\n"
            "  insightpulse score-leads data/leads.csv  # ICP scoring\n"
            "\n"
            "Documentation: https://github.com/interfluve-wav/insightpulse\n"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    sub = parser.add_subparsers(dest="command")

    # init (interactive setup wizard)
    sub.add_parser("init", help="Interactive setup wizard — create your .env")

    # demo (no-setup sample run)
    p_demo = sub.add_parser(
        "demo",
        help="See what InsightPulse does — sample data, no API keys needed",
    )
    p_demo.add_argument(
        "--record",
        action="store_true",
        help="Save this demo run to the state store (visible in `insightpulse history`)",
    )

    # run
    p_run = sub.add_parser(
        "run", help="Run the full pipeline (default: aggregate + synthesize + send + log)"
    )
    p_run.add_argument("--dry-run", action="store_true", help="Aggregate + synthesize only")
    p_run.add_argument("--live-test", action="store_true", help="Mark artefacts with [TEST]")
    p_run.add_argument("--greeting", default=None, help="Email greeting (default: Hi,)")
    p_run.add_argument("--sign-off", default=None, help="Email sign-off (default: — <sender_name>)")
    p_run.add_argument("--sender-name", default=None, help="Sender name used in sign-off")

    # status
    p_stat = sub.add_parser(
        "status",
        help="Show config + last run + health at a glance",
    )
    p_stat.add_argument("--json", dest="as_json", action="store_true", help="Output as JSON")

    # doctor
    p_doc = sub.add_parser("doctor", help="Validate env + probe each configured API")
    p_doc.add_argument("--json", dest="as_json", action="store_true", help="Output as JSON")

    # init-log
    p_init = sub.add_parser("init-log", help="Create the Notion log database")
    p_init.add_argument(
        "parent_page_id",
        nargs="?",
        default=None,
        help="Parent Notion page id (default: NOTION_LOG_PAGE_ID env)",
    )

    # history
    p_hist = sub.add_parser("history", help="Show past runs from the state store")
    p_hist.add_argument("--limit", type=int, default=20, help="Max runs to show (default: 20)")
    p_hist.add_argument("--json", dest="as_json", action="store_true", help="Output as JSON")

    # serve
    p_serve = sub.add_parser("serve", help="Start the FastAPI HTTP service + web UI")
    p_serve.add_argument("--host", default="0.0.0.0", help="Bind host (default: 0.0.0.0)")
    p_serve.add_argument("--port", type=int, default=8000, help="Bind port (default: 8000)")
    p_serve.add_argument("--reload", action="store_true", help="Auto-reload on code changes (dev)")

    # version
    sub.add_parser("version", help="Print version and exit")

    return parser


def _looks_unconfigured() -> bool:
    """True if the user hasn't run `init` yet — no .env, no API keys."""
    return bool(not os.getenv("LLM_PROVIDER") and not Path(".env").exists())


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s: %(message)s",
    )

    parser = _build_parser()
    if argv is None:
        argv = sys.argv[1:]

    # `--help` with no subcommand → print help and exit
    if argv and argv[0] in ("-h", "--help"):
        parser.print_help()
        return 0

    # No args at all → smart default (status, or onboarding nudge)
    if not argv:
        if _looks_unconfigured():
            print(console.banner("Welcome to InsightPulse", width=72))
            print()
            print(f"  {console.warn('No .env file found and no API keys set.')}")
            print()
            print(f"  {console.bold('See it work in 5 seconds (no setup):')}")
            print(f"    {console.cyan('insightpulse demo')}    — sample data, no API keys needed")
            print()
            print(f"  {console.bold('Then set up for real:')}")
            print(f"    {console.cyan('insightpulse init')}  — interactive setup wizard")
            print()
            print(f"  Or copy {console.cyan('.env.example .env')} and edit manually.")
            return 0
        return 0 if cmd_status() else 1

    # First arg is a flag (no subcommand) → treat as `insightpulse run <flags>`
    if argv[0].startswith("-"):
        argv = ["run", *argv]

    # First arg isn't a known subcommand → show help
    if argv[0] not in (
        "init",
        "demo",
        "run",
        "status",
        "doctor",
        "init-log",
        "history",
        "serve",
        "version",
    ):
        # Special-case: print a helpful message for the removed score-leads subcommand.
        if argv[0] == "score-leads":
            print(
                "⚠️  `insightpulse score-leads` has moved to its own package.\n"
                "   Install with: pip install leadpulse\n"
                "   Then run:     leadpulse score <csv>\n"
                "   Repo:         https://github.com/interfluve-wav/LeadPulse\n"
            )
            return 0
        parser.print_help()
        return 1

    args = parser.parse_args(argv)

    try:
        if args.command == "init":
            from insightpulse.init import cmd_init

            return cmd_init()
        if args.command == "demo":
            from insightpulse.demo import cmd_demo

            return cmd_demo(record=args.record)
        if args.command == "run":
            ok = cmd_run(
                dry_run=args.dry_run,
                live_test=args.live_test,
                greeting=args.greeting,
                sign_off=args.sign_off,
                sender_name=args.sender_name,
            )
            return 0 if ok else 1
        if args.command == "status":
            return 0 if cmd_status(as_json=args.as_json) else 1
        if args.command == "doctor":
            return 0 if cmd_doctor(as_json=args.as_json) else 1
        if args.command == "init-log":
            return 0 if cmd_init_log(args.parent_page_id) else 1
        if args.command == "history":
            return 0 if cmd_history(limit=args.limit, as_json=args.as_json) else 1
        if args.command == "serve":
            cmd_serve(host=args.host, port=args.port, reload=args.reload)
            return 0
        if args.command == "version":
            cmd_version()
            return 0

        parser.print_help()
        return 1
    except KeyboardInterrupt:
        print("\n⚠️  Interrupted")
        return 130


if __name__ == "__main__":
    sys.exit(main())
