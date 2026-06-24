# Release Checklist

This document describes the **end-to-end process** for cutting a release of
InsightPulse. It is the source of truth for "what needs to happen before the
tag is pushed, and what to do if something fails." Future maintainers
(including future-you) should be able to follow this checklist without
re-deriving the steps from `.github/workflows/release.yml`.

---

## At a glance

| Step | Who | Tool | Reversible? |
|---|---|---|---|
| 1. Resolve pre-release blockers | Maintainer | web UI (PyPI, GitHub) | n/a |
| 2. Update version + CHANGELOG | Maintainer | `git` | yes (just amend) |
| 3. Local commit + push | Maintainer | `git` | yes |
| 4. Create local annotated tag | Maintainer | `git tag -a` | yes (delete + retag) |
| 5. Push the tag | Maintainer | `git push --tags` | **partially** |
| 6. Workflow builds + publishes | GitHub Actions | `.github/workflows/release.yml` | mostly no (PyPI is one-shot) |
| 7. Verify the release | Maintainer | web UI + `pip install` | no |

Step 5 is the **point of no return** for the PyPI side. See
["What the tag push triggers"](#what-the-tag-push-triggers) below.

---

## What the tag push triggers

Pushing a tag matching `v*.*.*` triggers
[`.github/workflows/release.yml`](../../.github/workflows/release.yml), which
runs three things in sequence:

1. **Build** — `python -m build` produces a sdist (`.tar.gz`) and a wheel
   (`.whl`) in `dist/`.
2. **Publish to PyPI** — `pypa/gh-action-pypi-publish@release/v1` uploads
   both artifacts. **Uses trusted publishing** — the workflow has no PyPI
   credentials; PyPI verifies the upload is coming from the expected GitHub
   workflow via OIDC tokens. The "pending publisher" must be configured on
   the PyPI side (see step 1 below). **PyPI does not allow re-uploading the
   same version.** If the publish step fails, fix the issue and cut `v0.3.1`.
3. **Create a GitHub release** — `softprops/action-gh-release@v2` with
   `generate_release_notes: true` creates a release at
   `https://github.com/interfluve-wav/InsightPulse/releases/tag/vX.Y.Z`
   with auto-generated notes (grouped commits by PR), and attaches the
   wheel + sdist as download artifacts. **This is reversible** — you can
   delete a GitHub release and re-create it.

---

## Pre-release blockers (resolve BEFORE tagging)

These are the things that, if not done, will either fail the workflow or
ship something embarrassing. Resolve all of them before creating the tag.

### 1. PyPI trusted publisher is configured

The first time you publish `insightpulse` to PyPI, you need to set up
**trusted publishing** so the workflow can upload without API tokens:

- Sign in to <https://pypi.org> (create an account first if needed).
- Go to **Account settings → Publishing → Add a new pending publisher**.
- Fill in:
  - **PyPI project name:** `insightpulse`
  - **Owner:** `interfluve-wav`
  - **Repository name:** `InsightPulse`
  - **Workflow filename:** `release.yml`
  - **Environment name:** `pypi` (must match `environment: pypi` in
    `.github/workflows/release.yml`)
- Submit.

> **Test PyPI first?** If you want to verify the workflow before publishing
> to real PyPI, you can create a `pypa/gh-action-pypi-publish@release/v1`
> step that publishes to `https://test.pypi.org/` instead. See the PyPI
> trusted publishing docs. Not required for the v0.3.0 launch.

### 2. GitHub environment `pypi` exists

The workflow uses `environment: pypi` for an extra layer of protection.
Create it in the repo:

- Repo → **Settings → Environments → New environment**.
- Name: `pypi`.
- (Optional but recommended) Add protection rules: "Required reviewers" so
  no single maintainer can push a tag and immediately publish.
- (Optional) Restrict to the `main` branch.

### 3. CODE_OF_CONDUCT.md has a real contact

`CODE_OF_CONDUCT.md` currently has the placeholder
`insightpulse-conduct@interfluve-wav.example`. Replace it with a real
contact (team alias, personal email, or a link to GitHub Discussions once
Discussions is enabled in repo Settings).

### 4. No `Valeadator` / stale references in published metadata

The sdist metadata (`pip show insightpulse`, the PyPI sidebar, etc.) is
built from `pyproject.toml`. Before tagging, grep for project-name drift:

```bash
grep -ri 'valeadator' . --exclude-dir=.git --exclude-dir=.venv --exclude='*.egg-info' --exclude='*.pyc'
```

Expect to see one mention in `CHANGELOG.md` (the rename history). If you
see it in `pyproject.toml`, `README.md`, or `docs/*.html`, fix it.

### 5. The previous release's GitHub release is in a sane state

If `vX.Y.Z` was already published and you need to re-tag (e.g. fixed a
broken `release.yml`), delete the old GitHub release first. You cannot
push a tag whose name matches an existing GitHub release.

---

## Cutting a release

Once all pre-release blockers are resolved:

```bash
# 1. Bump version (single source of truth: insightpulse/version.py)
$EDITOR insightpulse/version.py            # e.g. 0.2.0 -> 0.3.0
$EDITOR pyproject.toml                     # same
$EDITOR tests/test_api.py                  # any version-string assertions
$EDITOR insightpulse/api.py                # app.version is imported from version.py

# 2. Update CHANGELOG.md
#    - Move [Unreleased] content to a new [X.Y.Z] - YYYY-MM-DD section
#    - Add a fresh empty [Unreleased] section above it
#    - Add a dated entry at the bottom (Keep a Changelog format)

# 3. Run the full test + lint + format suite locally
pytest tests/ -q
ruff check .
ruff format --check .

# 4. Commit
git add -A
git commit -m "Release v0.X.Y"

# 5. Push to main
git push

# 6. Create an ANNOTATED tag (not a lightweight tag)
git tag -a v0.X.Y -m "InsightPulse v0.X.Y — <one-line summary>

<bullet list of highlights>"

# 7. Verify the tag points at HEAD
git rev-parse v0.X.Y^{commit} HEAD    # both should be the same

# 8. Push the tag — this is the point of no return for PyPI
git push origin v0.X.Y

# 9. Watch the workflow
open https://github.com/interfluve-wav/InsightPulse/actions/workflows/release.yml

# 10. Verify the GitHub release was created
open https://github.com/interfluve-wav/InsightPulse/releases/tag/v0.X.Y

# 11. Verify the PyPI upload
pip install --upgrade insightpulse
insightpulse version
```

---

## If something goes wrong

### The build failed
- The `dist/` artifact is broken. Inspect the `Actions` log.
- Fix the build, **delete the failed tag** (`git push --delete origin v0.X.Y`
  and `git tag -d v0.X.Y`), recommit if needed, and re-tag. The PyPI side
  has not been touched, so you can still push the corrected tag.

### The PyPI publish failed
- **You cannot re-upload the same version.** You must cut a new version
  (e.g. `v0.X.Y+1` or `v0.X.(Y+1)`).
- Common causes:
  - **Trusted publisher not configured** — see "Pre-release blockers" #1.
  - **Wrong environment name** — `pypi` must match exactly.
  - **Version already exists on PyPI** — yank the bad version in the PyPI
    web UI, then cut `v0.X.(Y+1)`.
  - **Build artifact is invalid** — `pip install dist/insightpulse-*.whl`
    in a fresh venv to reproduce locally.

### The GitHub release failed but PyPI succeeded
- Rare, but it happens if PyPI is slow or the action is misconfigured. The
  PyPI upload is one-shot but the GitHub release is fully under your
  control:
  - Go to <https://github.com/interfluve-wav/InsightPulse/releases/new>.
  - Choose the existing `v0.X.Y` tag.
  - Click "Generate release notes" (or paste manually).
  - Attach the wheel + sdist from your local `dist/` (rebuild with
    `python -m build` if you deleted it).
  - Publish.

### You pushed the wrong tag (wrong commit, wrong version number)
- **Before the workflow runs:** `git push --delete origin v0.X.Y && git
  tag -d v0.X.Y`, fix the issue, re-tag, push again.
- **After the workflow has published to PyPI:** the version is locked.
  Yank the PyPI version (web UI → Project → Release → Options → Yank) and
  cut a new version.

### The release is broken (bug in the code, not the release process)
- Cut a patch release: `v0.X.(Y+1)`. Don't try to re-publish `v0.X.Y` —
  you can't.

---

## Post-release

After the workflow completes:

- [ ] Verify the GitHub release page renders correctly.
- [ ] Verify `pip install --upgrade insightpulse` works in a fresh venv.
- [ ] Verify `insightpulse demo` works in a fresh venv.
- [ ] Pin the release in the `#releases` channel (if you have one).
- [ ] Tweet / blog / Show HN about it.

---

## References

- [`.github/workflows/release.yml`](../../.github/workflows/release.yml) —
  the workflow file itself.
- [PyPI Trusted Publishing](https://docs.pypi.org/trusted-publishers/) —
  the OIDC mechanism that makes tokenless PyPI uploads possible.
- [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) — the format
  this project's `CHANGELOG.md` follows.
- [Semantic Versioning](https://semver.org/spec/v2.0.0.html) — version
  bump rules.
