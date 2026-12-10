# 2026-12-10 — One-shot dependency upgrade

## Symptom

User request: upgrade all dependencies in one shot after the py3.11
floor change.

## Diagnosis / Change

`uv lock --upgrade` (uv.lock backed up to /tmp/opencode/uv.lock.bak
first). 30 packages updated; key runtime moves:

- cryptography 50.0.2 → 51.0.1 (major)
- aiohttp 3.14.4 → 3.14.5
- tqdm: already latest (4.70.1)

Tooling: pytest 9.2.0, pytest-asyncio 1.5.0, ruff 0.17.6, mypy 2.4.1,
virtualenv 21.17.1, stevedore 5.10.0, pip 26.3.

## Commands

```
uv lock --upgrade
rm -rf .venv && uv sync
uv run pytest -q                      # 446 passed, 1 skipped
uv run pytest --cov=keychecker -q     # 82% (floor 80)
uv run ruff check keychecker tests    # clean
uv run mypy keychecker                # clean
aidc-scan                             # clean (changed scope)
```

## Verification

OSV querybatch: cryptography 51.0.1, aiohttp 3.14.5, filelock 4.4.1 —
no known vulns. PyPI JSON API: all three runtime deps are the latest
published versions. The DSA regression test from yesterday passes on
cryptography 51.x.

## Notes

`aidc-scan --all` reports shellcheck/bandit findings inside the
gitignored `.venv/` (tqdm's completion.sh, site-packages) — vendor
files, not project source. Consider making the full-repo scan respect
`.gitignore`.
