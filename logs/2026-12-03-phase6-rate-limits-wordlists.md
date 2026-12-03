# 2026-12-03 — Phase 6 part 1 (PLAN): rate-limit awareness, smart wordlists, bundled wordlist

## Target

- 6.1 GitHub API rate-limit handling (bounded retry + honest reporting)
- 6.3 `--smart-wordlist` candidate generation
- 6.7 bundled default wordlist (no user file required)

## Change

- `github.py`: retry loop on 403/429 — wait from `Retry-After`/`
  X-RateLimit-Reset`, capped 60s, ONE retry; persistent limiting sets
  `rate_limited=True` and `discover_organizations_only` surfaces
  `"rate_limited": true` + note ("provide --github-token"). Restored
  `import asyncio` (lost in Phase 2 when github.py had no asyncio usage).
- `keychecker/wordlist.py` (new): resolve_wordlist = discovery file (or
  packaged `data/default_wordlist.txt`, 43 seeds) + smart candidates
  (`{target}-{suffix}` × 30), deduped, file-first order.
- `cli.py`: `--smart-wordlist` flag; discovery mode on `--discovery` OR
  `--smart-wordlist`; wordlist resolved to a LIST and passed down;
  `--org/--no-org-discovery` accept the new source.
- `server_validator.discover_repositories`: path OR list param.
  `base.discover_repositories`: `wordlist_size` in results.
- Packaging: MANIFEST.in + `[tool.setuptools.package-data]`.
- Tests +14: rate-limit matrix, wordlist resolution, CLI rules, e2e.

## Debugging war story (two bugs in fresh code, caught by the new tests)

1. **Missing `import asyncio` in github.py**: the retry's
   `await asyncio.sleep(wait)` raised NameError instantly; the method's
   own `except Exception: return []` swallowed it — symptom was a silent
   `[]` after one call. Diagnosed through stages (golden-style A/B probe,
   exception printer) once `PYTHONDONTWRITEBYTECODE=1` invalidated the
   stale-pyc theory: every run compiles fresh, so behavior IS source —
   the NameError was the answer. `import asyncio` was lost in the Phase 2
   dead-code pass (legitimately — nothing used asyncio then).
2. **Infinite retry loop**: the attempt counter incremented only when a
   wait was schedulable — a 429 without usable headers spun forever (the
   original 120s suite timeout). Fix: consume the retry attempt on branch
   entry; header-less 429 falls to the honest rate_limited result.

## Commands

    pytest tests/ -q --cov=keychecker   # 361 passed, 79% (floor 74)
    ruff check --fix / format; mypy keychecker/; aidc-scan

## Verification

- Retry waits exactly the header value (recorder), cap enforced at 60s,
  second 429 → give-up, JSON surfacing asserted.
- Fresh-eyes review: no REAL findings; 6 MINORs addressed (note wording,
  limited_seen on retry-failure, reset-cap/negative-header tests, stale
  CLI text, empty-wordlist warning, zero-target validation tests).
  365 passed post-fix.

## Notes

- Rate-limit wait cap: a server demanding 3600s is treated as
  still-limited rather than stalling the CLI.
- Remaining Phase 6: 6.2, 6.4, 6.5, 6.6, 6.8.
