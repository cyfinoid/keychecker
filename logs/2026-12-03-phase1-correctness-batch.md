# 2026-12-03 — PLAN execution kickoff: single-release model + phase-1 correctness batch

## Symptom

- PLAN.md carried a multi-release mapping (v1.7.1 → v1.11.0); maintainer
  collapsed it to ONE version upgrade delivered as incremental signed
  commits.
- Test suite referenced the gitignored `test_keys/` dir → broken on fresh
  clones (tests/test_cli.py, test_json_output.py, test_custom_server.py).
- `GIT_SSH_COMMAND` interpolated the key path unquoted (base.py:484) →
  discovery broke on paths with spaces/metacharacters.
- README linked a missing CONTRIBUTING.md, claimed a docs/ tree that did
  not exist, kept a stale OIDC roadmap item; demo.py documented removed
  flags and wrote its demo key world-readable.

## Diagnosis

- Full-project review + explore-subagent deep dive (see DETAILED_CHANGELOG
  2026-12-03 planning entries); each claim re-verified directly
  (`grep asyncssh`, `git ls-files test_keys/`, code reads).
- New provider tests immediately caught a latent bug: the generic
  username-extraction pattern `successfully authenticated.*?(\w+)` is
  non-greedy and captured the literal word "as" on "authenticated as USER"
  banners.

## Change (with diff summary)

- `keychecker/plugins/base.py`
  - `import shlex`; `GIT_SSH_COMMAND` uses `shlex.quote(private_key_path)`.
  - `_extract_username_from_banner`: specific
    `successfully authenticated as (\w+)` pattern added before the generic
    fallback.
- `keychecker/plugins/azuredevops.py`: docstring documents
  `owner = organization/project` for valid `v3/{org}/{project}/{repo}`
  URLs. URL shape flagged for official-docs verification (web search
  unavailable today) — flagged, not silently assumed.
- `tests/conftest.py` (new): session-scoped `ed25519_key_file` fixture
  (cryptography-generated, mode 0600).
- `tests/test_custom_server.py`: KEY_PATH constant removed; autouse
  fixture injection (`self.key_path`); new quoting regression test.
- `tests/test_json_output.py`: fixture-based key path.
- `tests/test_cli.py`: neutral literal replaces `./test_keys/github`.
- `tests/test_providers.py` (new): ADO URL contract + banner
  classification — start of the Phase 3 safety net.
- `CONTRIBUTING.md`, `docs/security.md` (new); `Readme.md` security/roadmap
  reconciliation; `examples/demo.py` (current flags, 0600 key, ruff clean).

## Commands

    .venv/bin/python -m pytest tests/ -q
    mv test_keys /tmp/opencode/test_keys_backup && .venv/bin/python -m pytest tests/ -q; mv /tmp/opencode/test_keys_backup test_keys
    .venv/bin/ruff format --check keychecker/ tests/ examples/
    .venv/bin/ruff check keychecker/ tests/ examples/
    .venv/bin/mypy keychecker/
    ./examples/demo.py (via .venv/bin/python demo.py)
    aidc-scan

## Verification

- 162 passed (155 baseline + 7 new tests).
- Hermeticity: full suite green with `test_keys/` renamed away (156 passed
  at that point); directory restored afterwards.
- ruff format/check, mypy, demo run: all clean.
- aidc-scan: semgrep + gitleaks clean on first pass; bandit flagged B108
  (Medium) on the new tests' `/tmp` literals → paths now derive from
  `tmp_path` fixture; re-scan clean.
- Fresh-eyes subagent review: 2 REAL findings (known_hosts pollution +
  scan-gate honesty) and 3 MINOR (changelog duplicate headings, security
  doc permissions claim, CONTRIBUTING gate wording) — all fixed; 7
  findings refuted with specifics.

## Notes

- Azure DevOps banner wording/URL format: re-verify against Microsoft docs
  when network research is available (PLAN 6.5/6.6).
- Commit boundaries (maintainer signs with `git commit -S`): documented in
  DETAILED_CHANGELOG 2026-12-03 "PLAN execution kickoff" entry.
