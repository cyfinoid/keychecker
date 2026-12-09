# 2026-12-03 — Phase 7 (PLAN): CI 3-OS matrix, mypy on tests, pre-commit hooks

## Target

- 7.1 Windows/macOS CI matrix · 7.2 pre-commit · 7.3 mypy on tests ·
  7.4 coverage gate in CI · 7.5 weekly scheduled run

## Change

- ci.yml: os × python matrix (12 jobs, fail-fast false, runs-on from
  matrix); schedule cron Mon 03:17 UTC; lint-job mypy scope widened.
- 7.4 was already satisfied by the Phase 2 wiring (test job runs --cov;
  fail_under enforced) — verified, not changed.
- pyproject: mypy overrides for tests/* (relaxed def-annotation demands,
  check_untyped_defs on); pre-commit added to the dev group.
- .pre-commit-config.yaml: ruff + ruff-format hooks, SHA-pinned to
  f12be1eb… (v0.16.10) — same ruff as dev group/CI (verified the tag
  exists via the GitHub tags API before pinning; latest v0.17.6 would
  have drifted the toolchain).
- CONTRIBUTING.md: pre-commit section.
- scripts/test.sh: mypy scope widened to match.

## Fake-idiom type fixes (check_untyped_defs surfaced 8)

- method-assign fakes → setattr idiom (identify_user,
  _get_user_organizations_via_api, test_repository_access,
  _is_public_repo)
- ClassVar ORG_DISCOVERY_CAPABILITY per-instance shadow → setattr
- provider._session/_sleeps private attrs → setattr
- intentionally type-wrong _merge_orgs falsy-input test wrapped in
  cast(Any, …) with explanatory comment

## Commands

    uv lock (scratch uv 0.13.4) + uv lock --check
    python -c yaml.safe_load(ci.yml / .pre-commit-config.yaml)
    mypy keychecker/ tests/     # clean, 46 files
    pytest tests/ -q --cov=keychecker   # 383 passed

## Verification

- All gates clean. Fresh-eyes review: all 4 claims verified; 2 MINOR
  nuances applied (canonical ruff-check hook id; CONTRIBUTING scope
  wording) + cosmetic comment wrap. 383 passed post-fix.

## Notes

- First macOS/Windows CI runs may surface platform-only failures —
  triage as follow-ups (that visibility is the point of 7.1).
- Coverage gate (7.4) already active via Phase 2 wiring — verified.
