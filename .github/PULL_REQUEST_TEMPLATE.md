<!-- Thanks for the PR! Please fill out the sections below. -->

## What does this do?

<!-- One or two sentences. What does the code change and why? -->

## Related issue

<!-- `Fixes #<issue-number>` or `Closes #<issue-number>`, or "none" -->

## Type of change

- [ ] Bug fix
- [ ] New feature
- [ ] Refactor (no behavior change)
- [ ] Documentation
- [ ] Test
- [ ] Other (describe):

## How to test

<!--
  Concrete steps to verify this works.
  Include commands a reviewer can copy-paste.
  If you added a CLI command, show the new help output.
  If you added a UI feature, include a screenshot.
-->

```bash
pytest tests/
ruff check insightpulse/ tests/
```

## Checklist

- [ ] `make test` passes (127 tests, 1 skipped)
- [ ] `make lint` is clean (ruff + format)
- [ ] New code has type hints
- [ ] New public functions have docstrings
- [ ] I added tests for new behavior (or explained why not)
- [ ] I didn't break any existing tests
- [ ] I didn't introduce new lint warnings
- [ ] If this adds a new dependency, it's in `pyproject.toml` + `requirements.txt`
- [ ] I read `CONTRIBUTING.md`
- [ ] I read `SECURITY.md` (no security issues introduced)

## Screenshots / output

<!-- If relevant, paste the output of `insightpulse demo` or the API response. -->
