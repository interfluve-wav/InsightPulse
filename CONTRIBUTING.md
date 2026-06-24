# Contributing

Thanks for your interest in contributing to InsightPulse! This document
covers the workflow, conventions, and how to get your PR merged.

## Quick start

```bash
# 1. Fork & clone
git clone https://github.com/your-fork/InsightPulse.git
cd InsightPulse

# 2. Install with dev dependencies
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev,pandas]"

# 3. Run the test suite + linter (must pass)
make test
make lint

# 4. Run the app
make run-dry   # safe, no email sent
make serve     # http://localhost:8000  (also serves the web UI at /)
```

## What to work on

- **Bug reports**: open an issue with steps to reproduce.
- **New source** (Jira, Asana, ClickUp, etc.): add a `fetch_<name>` function in
  `insightpulse/data_aggregator.py` + register it in `aggregate()` + add a
  `check_<name>()` in `insightpulse/doctor.py` + tests.
- **New LLM provider**: add a `_call_<provider>()` in
  `insightpulse/llm_synthesizer.py` + a route in `synthesize()` + a
  `_RISK_MODEL_BY_PROVIDER` entry.
- **Web UI tweaks**: edit `insightpulse/webui/index.html` (single file, no
  build step).

## Code conventions

- **Style**: `ruff format` (config in `pyproject.toml`); `ruff check` must be
  clean. Run `make format` before committing.
- **Type hints**: required on all public functions. `from __future__ import
  annotations` at the top of every module.
- **Docstrings**: required on public functions; one-line summary, blank line,
  details.
- **Tests**: required for any new feature or bug fix. Use `unittest.mock.patch`
  for HTTP calls; never hit the network in tests. Use the `tmp_path` fixture
  for the state DB.
- **Imports**: stdlib first, third-party second, local last. Blank line
  between groups. Avoid `from module import *`.
- **Logging**: `logger = logging.getLogger(__name__)`. Use `%s` formatting
  (not f-strings) in logger calls.
- **Errors**: catch specific exceptions; let the rest propagate. Don't
  swallow exceptions silently.

## Commit & PR

- **Branch names**: `feat/...`, `fix/...`, `chore/...`, `docs/...`,
  `refactor/...`.
- **Commit messages**: short imperative subject (≤ 50 chars), blank line,
  body explaining *why*, references to issues.
- **PRs**: must pass `make test && make lint`. New features need tests; bug
  fixes need a regression test. Keep PRs focused — one concern per PR.

## Security

- Never commit `.env`, API keys, or any file with secrets.
- If you find a security issue, please email
  [email protected] (do not file a public issue).
- See [SECURITY.md](SECURITY.md) for the security policy and supported
  versions.

## Release process

Maintainers only:

1. Bump `__version__` in `insightpulse/version.py` and `insightpulse/__init__.py`.
2. Update `CHANGELOG.md` with the release date.
3. Tag the commit: `git tag v0.X.Y && git push --tags`.
4. The release workflow at `.github/workflows/release.yml` builds the wheel
   and publishes to PyPI.

## License

By contributing, you agree that your contributions will be licensed under
the MIT License. See [LICENSE](LICENSE).
