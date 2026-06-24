"""Shared pytest fixtures for the InsightPulse test suite.

Sets required environment variables BEFORE any test module imports the api
package (which fails fast at import time if INSIGHTPULSE_API_TOKEN is unset).

This must run at MODULE IMPORT time (i.e. when conftest.py is first loaded by
pytest, before collection of test modules), so the env vars are set as the
first thing in this file — before any other imports.
"""

from __future__ import annotations

import os

# Set env vars immediately on import, before any test module imports the api
# package. The api module's top-level code reads INSIGHTPULSE_API_TOKEN and
# raises RuntimeError if it's missing.
TEST_API_TOKEN = "test-bearer-token-min-16chars-please-rotate"
os.environ.setdefault("INSIGHTPULSE_API_TOKEN", TEST_API_TOKEN)
os.environ.setdefault("LLM_PROVIDER", "groq")
os.environ.setdefault("GROQ_API_KEY", "gsk_test_key")
# Skip the load_dotenv(override=True) reload in config.py so monkeypatched
# env vars in tests aren't overwritten by the user's real .env file.
os.environ.setdefault("INSIGHTPULSE_SKIP_DOTENV", "1")
# Clear the personalization envs so to_email() tests are deterministic.
for var in (
    "INSIGHTPULSE_SENDER_NAME",
    "INSIGHTPULSE_GREETING",
    "INSIGHTPULSE_SIGN_OFF",
):
    os.environ.pop(var, None)

import pytest  # noqa: E402  (env-var setup must run before this import)


@pytest.fixture
def auth_headers():
    """Default ``Authorization: Bearer …`` header for API tests."""
    return {"Authorization": f"Bearer {TEST_API_TOKEN}"}
