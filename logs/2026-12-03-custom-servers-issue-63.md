# 2026-12-03 — Custom server support: --server / --servers-file / --ssh-user (issue #63)

## Context

Issue #63 (anantshri, Backlog): "a custom server config flag which allows me
to check git user against a single server or list of servers" + "a custom
username config in case they have changed user from git to something else".
Plan prepared in-session and agreed with the user (including the file-based
server list and a global `--ssh-user`). Implementation done in the
container on `bh-eu-prep`; **no commit** — user commits with signing.

## Key semantic decision

"Custom username" = the SSH **login** user (`ServerConfig.username`, the
`git` in `git@host`), not the discovered account username. Docs and help
text state this explicitly to avoid confusion.

## Change

- New CLI flags: `--server [TYPE@]HOST[:PORT]` (repeatable + comma-separated),
  `--servers-file FILE` (one per line, `#` comments/blanks skipped), and
  `--ssh-user NAME` (default `git`, custom targets only).
- Types: `gitlab` / `gitea` / `github` / `generic` (default). New providers:
  `GenericSSHProvider` (generic.py), `GiteaSelfHostedProvider` (gitea.py),
  `GitHubEnterpriseProvider` (github.py, SSH-only — all api.github.com
  paths overridden). `GitLabSelfHostedProvider` (pre-existing dead code)
  wired up and fixed (identify_user, username param, denied-before-success
  ordering).
- `ServerValidator.add_custom_servers()` registers targets under
  collision-safe display names (`TYPE-HOST[:PORT]` via new
  `custom_server_display_name()` in plugins/base.py).
- CLI rules: `--server` alone → customs only (no default six); with
  `--validate` → both; conflict with `--no-validate` rejected;
  `--ssh-user` without targets rejected; missing/empty servers file
  rejected; discovery requires exactly one target overall.
- Results/CSV/JSON keying unchanged (display names); exit codes unchanged.
- Docs: Readme (Supported Servers subsection, options, examples),
  CHANGELOG [Unreleased], DETAILED_CHANGELOG 2026-12-03 entry.
- `.gitleaks.toml`: `tests/test_key_errors.py` added to the existing
  fake-key-fixture allowlist (gitleaks flagged its synthetic corrupted-SSH
  header strings; same rationale as the pre-existing
  `tests/test_key_analyzer.py` entry).
- Readme/help: CSV consumers should split `provider:username` on the last
  colon (custom display names may contain colons).

## Commands

```bash
.venv/bin/python -m pytest -q                       # 142 passed
.venv/bin/python -m ruff check keychecker/ tests/
.venv/bin/python -m ruff format --check keychecker/ tests/
.venv/bin/python -m mypy keychecker/
```

## Verification

- 155/155 tests (81 prior + 74 in tests/test_custom_server.py).
- All linters/type checks clean; `aidc-scan` exit 0.
- E2E smoke: `--server gitlab@git.corp.com:2222 --json -` → custom display
  name in validation with real connection-refused verdict, exit code 2.
- Fresh-eyes subagent review: 1 MAJOR + 4 MINOR + 5 NIT, all fixed
  (port-aware repo URLs via `build_repo_url`, clean servers-file IO errors,
  `--ssh-user` default=None rule, CSV last-colon docs, branch coverage,
  trailing comments, table lockstep test, GHE behavioral aiohttp test).
  Details in DETAILED_CHANGELOG 2026-12-03. `aidc-review-record` not
  available in this container; outcome recorded here.

## Notes / gotchas hit

- Instance-attached fakes (`monkeypatch.setattr(obj, "method", fn)`) are
  called WITHOUT self — fakes must be plain functions.
- Registry lookups lowercase keys → hostnames canonicalized lowercase at
  parse time.
- Denial patterns must be checked before product catch-alls: "Permission
  denied for gitlab user" previously matched the `"gitlab"` success signal
  (regression test added).
- `GitLabProvider.test_repository_access` still hardcodes
  `git@gitlab.com:` (pre-existing, untouched); self-hosted variants are
  config-driven.
- Phase 2 (deferred by agreement): per-line login-user override, API org
  discovery for self-hosted GitLab/Gitea, bare-host banner probing.
