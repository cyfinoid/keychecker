# 2026-12-03 — Phase 2 hygiene batch: asyncssh, dead code, coverage, SBOM policy

## Symptom

- `asyncssh>=2.24.1` declared in pyproject/requirements/lock but never
  imported anywhere.
- Dev deps defined twice (extras block + PEP 735 group) and a third time in
  requirements.txt.
- `scripts/test.sh` printed "Running tests with coverage…" then ran bare
  pytest; CI had no coverage story.
- Dead code: `ServerValidator.validate_servers`/`add_provider`/
  `get_supported_servers`, three `GitHubProvider` methods,
  `requires_repo_path` branches in `utils/output.py`, `HAS_TQDM`/`
  HAS_AIOHTTP` optional-import guards.
- `sbom/` (~1.2 MB generated JSON) committed to git.

## Diagnosis

- grep confirmed zero references to every dead symbol; setup-dev.sh used
  `.[dev]` extras while ci.yml used `--all-extras` — both resolved to the
  same duplicated list; system uv is 0.10.12 and rejected by the project's
  `[tool.uv] required-version` (>=0.13,<0.14), so re-locking needed a
  pinned scratch venv.

## Change

- pyproject.toml: asyncssh removed; extras block removed; pytest-cov added
  to dev group; `[tool.coverage.run]` branch mode + `[tool.coverage.report]`
  `fail_under = 49`.
- uv.lock re-locked with scratch uv 0.13.4 (`/tmp/opencode/uvenv`);
  `uv lock --check` passes.
- requirements.txt → runtime deps only; setup-dev.sh → `uv sync`;
  ci.yml/publish.yml → `uv sync`; ci.yml test job runs with coverage;
  scripts/test.sh runs pytest with `--cov` and enforces the gate.
- Dead code deleted (see DETAILED_CHANGELOG 2026-12-03 Phase 2 entry);
  README example output line updated (bitbucket → "authenticated ✅").
- `git rm -r --cached sbom/` + `.gitignore` entry + policy note in
  docs/security.md.

## Commands

    python3 -m venv /tmp/opencode/uvenv && /tmp/opencode/uvenv/bin/pip install uv==0.13.4
    /tmp/opencode/uvenv/bin/uv lock && /tmp/opencode/uvenv/bin/uv lock --check
    .venv/bin/pip install pytest-cov   # for local gate runs
    .venv/bin/python -m pytest tests/ -q --cov=keychecker
    .venv/bin/ruff check keychecker/ tests/ examples/
    .venv/bin/ruff format --check keychecker/ tests/ examples/
    .venv/bin/mypy keychecker/
    aidc-scan

## Verification

- 162 passed; coverage gate green at 50.59% (was 49.64% before dead-code
  removal — deleting untested dead lines raises coverage).
- Gate proven to bite: floor 50 → FAIL (raw 49.64%, display-rounded 50%);
  floor settled at 49 for cross-version variance (CI 3.10–3.13).
- asyncssh: zero references anywhere; lock in sync.
- Fresh-eyes subagent review of the finished diff: 1 MINOR (stale
  `requires_repo_path` key in tests/test_csv_output.py fixture — fixed),
  1 REFUTED (egg-info build artifact), no REAL findings; earlier
  mid-implementation self-review caught the two leftover `HAS_AIOHTTP`
  refs and an E402 import-order issue — all fixed.

## Notes

- `api_available` stays in JSON output, now constant `True` (schema
  compatibility; aiohttp is a hard dep).
- sbom deletions are staged in the index — the sbom commit must be the
  FIRST commit the maintainer runs in this batch, or the staged deletions
  leak into an earlier commit.
