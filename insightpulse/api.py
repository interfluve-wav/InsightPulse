"""InsightPulse — FastAPI HTTP service.

Exposes the InsightPulse pipeline as a JSON HTTP API.

Pipeline: aggregate data from configured sources → LLM synthesizes a structured
weekly update → send via email and log to Notion.

The endpoints are intentionally a thin layer over the existing pipeline. The
CLI in ``insightpulse.run`` and this API share the same pipeline steps; the
state store (``insightpulse.state``) is what gives us a queryable history of
runs.
"""

from __future__ import annotations

import json
import logging
import os
from datetime import datetime
from pathlib import Path

from fastapi import BackgroundTasks, FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel

from insightpulse.version import __version__

logger = logging.getLogger(__name__)

# Optional collaborators. state.py and doctor.py are owned by another sub-agent;
# we tolerate their absence at import time so the rest of the API still works
# (the affected endpoints will return 503 / a stub when they're unavailable).
try:
    from insightpulse import state as _state

    STATE_AVAILABLE = True
except ImportError:
    _state = None  # type: ignore[assignment]
    STATE_AVAILABLE = False
    logger.warning("insightpulse.state not importable — /runs listing endpoints will return 503")

try:
    from insightpulse import doctor as _doctor

    DOCTOR_AVAILABLE = True
except ImportError:
    _doctor = None  # type: ignore[assignment]
    DOCTOR_AVAILABLE = False
    logger.warning("insightpulse.doctor not importable — /ready will return a stub result")


# Bearer-token auth: required for all routes except /health, /ready, and the
# web UI at / (so a user can open the UI in a browser before they've saved a
# token). The token is read from INSIGHTPULSE_API_TOKEN at app startup; if
# it's not set, we auto-generate a temporary one and print it loudly so the
# user can copy it into the UI. Set INSIGHTPULSE_API_TOKEN in your .env for
# a stable token across restarts.
_API_TOKEN: str | None = os.getenv("INSIGHTPULSE_API_TOKEN")
_PUBLIC_PATHS = {"/health", "/ready", "/", "/index.html", "/docs", "/openapi.json", "/redoc"}


def _banner(s: str) -> str:
    """Pad a string for a clear startup banner."""
    return f"\n{'=' * 70}\n{s}\n{'=' * 70}\n"


if not _API_TOKEN:
    import secrets as _secrets

    _API_TOKEN = _secrets.token_urlsafe(32)
    print(
        _banner(
            "FIRST-RUN: generated a temporary API token.\n"
            "  Copy this into the Settings card in the web UI:\n"
            f"    {_API_TOKEN}\n"
            "  For a permanent token, set INSIGHTPULSE_API_TOKEN in your .env"
        )
    )
elif len(_API_TOKEN) < 16:
    raise RuntimeError(
        "INSIGHTPULSE_API_TOKEN is too short (must be ≥ 16 characters). "
        'Generate a stronger one with: python -c "import secrets; print(secrets.token_urlsafe(32))"'
    )


def _check_bearer(request: Request) -> None:
    """Reject requests without a valid ``Authorization: Bearer <token>`` header.

    The /health and /ready routes are exempt (probe convention). All other
    routes require the token. Uses constant-time comparison to avoid timing
    oracles.
    """
    if request.url.path in _PUBLIC_PATHS:
        return

    auth_header = request.headers.get("authorization") or ""
    if not auth_header.startswith("Bearer "):
        raise HTTPException(
            status_code=401,
            detail="Missing Authorization: Bearer <token> header",
            headers={"WWW-Authenticate": 'Bearer realm="insightpulse"'},
        )
    provided = auth_header.removeprefix("Bearer ").strip()

    # Constant-time comparison so a brute-force attacker can't infer the token
    # length via response timing.
    import hmac

    if not hmac.compare_digest(provided, _API_TOKEN or ""):
        raise HTTPException(
            status_code=401,
            detail="Invalid bearer token",
            headers={"WWW-Authenticate": 'Bearer realm="insightpulse"'},
        )


app = FastAPI(
    title="InsightPulse",
    description=(
        "Automated stakeholder update pipeline. "
        "Pulls data from Linear, GitHub, Notion, Stripe, Slack → "
        "LLM synthesizes a structured weekly update → "
        "sends via email and logs to Notion."
    ),
    version=__version__,
)

# ---------- Web UI ----------

WEBUI_DIR = Path(__file__).parent / "webui"


@app.get("/", include_in_schema=False)
@app.get("/index.html", include_in_schema=False)
def root() -> FileResponse:
    """Serve the single-page web UI."""
    return FileResponse(WEBUI_DIR / "index.html", media_type="text/html")


# CORS is wide-open but every non-probe request still requires a valid bearer
# token, so cross-origin browsers can read the response but cannot trigger
# any state-changing action without the secret.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def _auth_middleware(request: Request, call_next):
    """Run bearer-token check on every request before the route handler."""
    try:
        _check_bearer(request)
    except HTTPException as exc:
        from fastapi.responses import JSONResponse

        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": exc.detail},
            headers=exc.headers or {},
        )
    return await call_next(request)


# ---------- Request/Response models ----------


class RunRequest(BaseModel):
    dry_run: bool = False
    live_test: bool = False
    period_start: str | None = None
    period_end: str | None = None
    greeting: str | None = None
    sign_off: str | None = None


class RunAccepted(BaseModel):
    id: str
    status: str
    period_start: str
    period_end: str


class ResendRequest(BaseModel):
    to_recipients: list[str] | None = None


class ResendResponse(BaseModel):
    status: str
    detail: str | None = None


# ---------- Health & readiness ----------


@app.get("/health", tags=["meta"])
def health() -> dict:
    """Liveness probe. Always returns 200."""
    return {"status": "ok", "version": app.version}


@app.get("/ready", tags=["meta"])
def ready() -> dict:
    """Readiness probe. Runs doctor checks. Returns 200 if all configured
    sources are healthy, 503 if any errored.
    """
    if not DOCTOR_AVAILABLE:
        return {
            "summary": {"ok": 0, "warning": 0, "error": 0, "skipped": 0},
            "note": "doctor module not available",
        }

    from insightpulse.config import load_config

    try:
        results = _doctor.run_doctor(load_config())
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("Doctor check failed")
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    summary = results.get("summary", {})
    if summary.get("error", 0) > 0:
        raise HTTPException(status_code=503, detail=results)
    return results


# ---------- Pipeline runner (shared between CLI and API) ----------


def _coerce_datetime(value: str | None) -> datetime | None:
    """Parse an ISO date or datetime string, or return None.

    Accepts both ``...Z`` and ``+00:00``-style UTC suffixes.
    """
    if value is None:
        return None
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _override_period(
    config,
    period_start: str | None,
    period_end: str | None,
):
    """Mutate the config in place to use the requested period, if provided.

    Returns the config (so callers can chain).
    """
    if period_start is not None:
        config.period_start = datetime.fromisoformat(period_start.replace("Z", "+00:00"))
    if period_end is not None:
        config.period_end = datetime.fromisoformat(period_end.replace("Z", "+00:00"))
    return config


def run_pipeline_sync(
    dry_run: bool = False,
    live_test: bool = False,
    period_start: str | None = None,
    period_end: str | None = None,
    greeting: str | None = None,
    sign_off: str | None = None,
) -> dict:
    """Run the full pipeline synchronously.

    Thin wrapper around :func:`insightpulse.pipeline.run_pipeline` that the
    FastAPI background task calls. The CLI uses the same pipeline directly,
    so the two entry points can't drift.
    """
    from insightpulse.pipeline import run_pipeline

    return run_pipeline(
        dry_run=dry_run,
        live_test=live_test,
        greeting=greeting,
        sign_off=sign_off,
        period_start=period_start,
        period_end=period_end,
    )


# ---------- Run endpoints ----------


@app.post(
    "/runs",
    response_model=RunAccepted,
    status_code=202,
    tags=["runs"],
)
def create_run(req: RunRequest, background_tasks: BackgroundTasks) -> RunAccepted:
    """Trigger a pipeline run. Returns immediately with a run id; the actual
    pipeline runs in the background.

    Note: background task failures are recorded in the state row
    (``email_status="failed"``). Callers should poll ``GET /runs/{period_key}``
    to check the result of a run they started.
    """
    from insightpulse.config import load_config

    config = load_config()
    period_start_dt = _coerce_datetime(req.period_start) or config.period_start
    period_end_dt = _coerce_datetime(req.period_end) or config.period_end

    period_key = period_start_dt.date().isoformat()
    background_tasks.add_task(
        run_pipeline_sync,
        dry_run=req.dry_run,
        live_test=req.live_test,
        period_start=req.period_start,
        period_end=req.period_end,
        greeting=req.greeting,
        sign_off=req.sign_off,
    )
    return RunAccepted(
        id=period_key,
        status="started",
        period_start=period_start_dt.isoformat(),
        period_end=period_end_dt.isoformat(),
    )


@app.get("/runs", tags=["runs"])
def list_runs(limit: int = Query(20, ge=1, le=100)) -> list[dict]:
    """List past runs, newest first."""
    if not STATE_AVAILABLE:
        raise HTTPException(status_code=503, detail="state store not available")

    rows = _state.list_runs(limit=limit)
    return [
        {
            "period_key": r.get("period_key"),
            "started_at": r.get("started_at"),
            "completed_at": r.get("completed_at"),
            "email_status": r.get("email_status"),
            "log_url": r.get("log_url"),
            "subject": r.get("subject"),
        }
        for r in rows
    ]


@app.get("/runs/{period_key}", tags=["runs"])
def get_run(period_key: str) -> dict:
    """Get full details of a single run. 404 if not found."""
    if not STATE_AVAILABLE:
        raise HTTPException(status_code=503, detail="state store not available")

    row = _state.get_run(period_key)
    if row is None:
        raise HTTPException(status_code=404, detail=f"run {period_key!r} not found")
    return _deserialize_run(row)


@app.get("/runs/{period_key}/update", tags=["runs"])
def get_run_update(period_key: str) -> dict:
    """Get the rendered subject + body for a past run."""
    if not STATE_AVAILABLE:
        raise HTTPException(status_code=503, detail="state store not available")

    row = _state.get_run(period_key)
    if row is None:
        raise HTTPException(status_code=404, detail=f"run {period_key!r} not found")
    return {
        "period_key": row.get("period_key"),
        "subject": row.get("subject") or "",
        "body": row.get("body") or "",
    }


@app.post(
    "/runs/{period_key}/resend",
    response_model=ResendResponse,
    tags=["runs"],
)
def resend_run(period_key: str, req: ResendRequest) -> ResendResponse:
    """Re-send the email for a past run. Uses stored body and subject.
    Optional recipient override.
    """
    from insightpulse.gmail_client import send_email

    if not STATE_AVAILABLE:
        raise HTTPException(status_code=503, detail="state store not available")

    row = _state.get_run(period_key)
    if row is None:
        raise HTTPException(status_code=404, detail=f"run {period_key!r} not found")

    subject = row.get("subject") or ""
    body = row.get("body") or ""
    if not subject and not body:
        return ResendResponse(status="failed", detail="no stored subject/body for this run")

    sent = send_email(
        subject=subject,
        body=body,
        to_recipients=req.to_recipients,
    )
    if sent:
        return ResendResponse(status="sent")
    return ResendResponse(status="failed", detail="send_email returned False")


# ---------- helpers ----------

_JSON_COLUMNS = {
    "highlights_json": "highlights",
    "risks_json": "risks",
    "next_week_json": "next_week",
    "sources_json": "sources",
}


def _deserialize_run(row: dict) -> dict:
    """Strip the ``*_json`` columns and decode them as native lists."""
    out = dict(row)
    for json_col, friendly in _JSON_COLUMNS.items():
        raw = out.pop(json_col, None)
        if raw is None or raw == "":
            out[friendly] = []
            continue
        try:
            out[friendly] = json.loads(raw)
        except (ValueError, TypeError):
            out[friendly] = []
    return out
