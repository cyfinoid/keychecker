# 2026-12-03 — Release prep: 1.7.0

## Context

Preparing the next release after 1.6.0. The `[Unreleased]` changes are all
backwards-compatible features (custom servers #63, `--json` #6, clearer key
errors #8, uv cache #4, trusted publishing #19, dependency bumps #57–#62),
so semver → **1.7.0** (minor). Followed the 1.6.0 release-prep convention
from DETAILED_CHANGELOG. No commit made; user commits with signing
(`-S` / `commit.gpgsign`).

## Change

- `pyproject.toml` `version` and `keychecker/__init__.py` `__version__` →
  **1.7.0** (the two places `publish.yml` cross-checks against the tag).
- `uv.lock`: re-locked; keychecker entry → 1.7.0; `[options]` P7D block
  restored verbatim (uv 0.13.4 strips it on every lock/sync write —
  restored twice this session after `uv lock` and again after `uv sync`;
  final diff is exactly the one version line).
- `CHANGELOG.md`: `[Unreleased]` promoted to `[1.7.0] - 2026-12-03`; fresh
  empty skeleton (Added/Changed/Deprecated/Removed/Fixed/Security) on top.
- `sbom/code.*.json`: regenerated via `aidc-scan` license gate. Gotcha: the
  first regeneration still embedded keychecker **1.6.0** — stale
  `build/` + `keychecker.egg-info/` artifacts, then the `.venv` editable
  install's dist-info (1.6.0) were being catalogued. Fixed by
  `rm -rf build keychecker.egg-info` + `uv sync --all-extras` (venv
  rebuilt at 1.7.0) before the final scan; CDX now contains only 1.7.0.
  SPDX records keychecker with `version: None` — verified pre-existing in
  the committed 1.6.0 SBOM (syft editable-install quirk), not a regression.
- Date bookkeeping: the issue-63 session log and DETAILED_CHANGELOG entry
  were mislabeled 2026-12-04; renamed
  `logs/2026-12-03-custom-servers-issue-63.md` and corrected headings
  (`git mv` + sed, both work sessions happened 2026-12-03).

## Commands

```bash
.venv/bin/uv lock                      # then restore [options]
.venv/bin/uv sync --all-extras         # venv metadata → 1.7.0; restore [options] again
rm -rf build keychecker.egg-info       # stale 1.6.0 artifacts
aidc-scan                              # regenerates sbom/, exit 0
# scratch-copy build verification:
cp -r /workspace /tmp/relscratch && cd /tmp/relscratch
rm -rf .venv build keychecker.egg-info dist
/workspace/.venv/bin/uv build          # keychecker-1.7.0.tar.gz + .whl
/workspace/.venv/bin/uv tool run twine check dist/*   # PASSED (both)
.venv/bin/python -m keychecker --version   # keychecker 1.7.0
.venv/bin/python -m pytest -q          # 155 passed
ruff check / format --check / mypy     # clean
```

## Verification

- `pytest -q` → 155 passed; ruff check/format; mypy — all clean.
- `keychecker --version` → `keychecker 1.7.0`.
- `uv build` sdist + wheel both `twine check` PASSED; sdist `__init__.py`
  carries 1.7.0.
- CDX SBOM: keychecker 1.7.0 only. `aidc-scan` exit 0.
- `git diff uv.lock` = single version line; `[options]` intact.

## Notes

- Do not run `uv lock` / `uv sync` again before committing — each run
  strips the `[options]` block from `uv.lock` and it must be restored
  manually (recurring quirk, documented since 1.6.0).
- Maintainer release checklist (cannot be done from here):
  1. commit these changes (signed) → merge/push `bh-eu-prep` → `main`
  2. **PyPI + TestPyPI pending publishers** (owner `cyfinoid`, repo
     `keychecker`, workflow `publish.yml`) — required before the release,
     or `publish-pypi` (trusted publishing) fails (issue #19)
  3. tag `v1.7.0`, publish the GitHub release → version-consistency check
     + OIDC publish run automatically
  4. after first successful trusted publish: revoke
     `PYPI_API_TOKEN`/`TESTPYPI_API_TOKEN` secrets
