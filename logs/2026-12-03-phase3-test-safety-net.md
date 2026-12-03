# 2026-12-03 — Phase 3 test safety net (PLAN): +141 tests, two real bugs caught

## Symptom

- 16 of 19 providers had zero tests; branch coverage 50.59%.
- No coverage of `utils/output.py` human paths, `base.py` SSH internals
  (UseKeychain branch), or the default-provider CLI path.

## Diagnosis / what the net caught

Two real bugs surfaced while writing the tests:

1. `base.py` `_run_ssh_command`: `return (proc.returncode or -1, ...)` —
   `0 or -1` evaluates to `-1`, so any server exiting 0 after successful
   authentication was reported as the failure sentinel and, with an
   unrecognized banner, classified "Authentication failed - unknown
   error". Found because `test_base_argv_core_options` expected (0,'','')
   and got (-1,'','').
2. `cli.py` `run_analysis`: exit 2 (all unreachable) and 3 (discovery
   empty) overwrote exit 4 (flagged key). Found because the DSA-key e2e
   asserted 4 and got 2.

## Change

- `tests/test_providers.py`: PROVIDER_MATRIX (banner contract × 15
  providers), shared failure classifications, URL_MATRIX (per-provider
  ls-remote shapes), HF anonymous/fallback branches, identify_user, org
  stubs (HF excluded — real heuristic discovery, not a stub).
- `tests/test_output.py` (new): key-analysis, single/multi validation,
  repo-discovery grouping, full-analysis formatting.
- `tests/test_base_ssh.py` (new): argv construction, platform-gated
  UseKeychain (parametrized `_IS_MACOS`), port/command handling, timeout,
  GIT_SSH_COMMAND quoting/known_hosts/UseKeychain.
- `tests/test_cli.py`: default-provider e2e (JSON asserts exactly
  DEFAULT_PROVIDERS), unreachable → 2, DSA-key e2e → 4 wins.
- Bugfixes: `base.py` None-guarded returncode; `cli.py` reordered
  precedence (4 > 3 > 2 > 0); README exit-code precedence note.
- `pyproject.toml`: `fail_under` 49 → 74.

## Commands

    .venv/bin/python -m pytest tests/ -q --cov=keychecker        # 303 passed, gate green
    .venv/bin/pytest tests/test_providers.py --durations=3       # found the 21s HF hang
    .venv/bin/ruff check / format --check keychecker/ tests/ examples/
    .venv/bin/mypy keychecker/

## Verification

- 303 passed (162 → 303), coverage 50.59% → 75%, zero warnings, all
  gates clean.
- Fresh-eyes subagent review: no REAL findings (1 MINOR fixture cleanup,
  1 REFUTED egg-info artifact).

## Notes

- HuggingFace `discover_organizations` performs real heuristic network
  probes — do NOT call it without fakes in tests; dedup with GitHub's
  version is PLAN 4.4.
- Formatter repo-dict contract: `owner`, `repository`, `full_name`,
  `type` — fixtures must mirror the actual pipeline output.
