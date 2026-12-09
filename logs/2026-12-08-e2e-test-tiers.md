# 2026-12-08 — End-to-end test tiers (loopback sshd, real HTTP, live smoke)

## Symptom / goal

Question raised in review: "Do we have proper testcases — not just unit
tests but end-to-end use-case testcases?" Investigation found ~300
tests across 15 files, all hermetic-by-fake: `_run_ssh_command` /
`_run_git_ls_remote` were monkeypatched everywhere (`tests/` grep for
`create_subprocess_exec` showed only fake_exec patterns), so the real
ssh spawn path, the public-key handshake, GitHub's exit-1-with-success-
banner shape, real `git ls-remote`, and HTTP wire behavior were never
exercised. PLAN.md 5.4 (aiohttp org-discovery tests) was still open.

Goal: add genuine e2e tiers without breaking the hermetic default
(CONGRIBUTING.md mandated "tests must never touch the network" — the
policy needed re-scoping to tiers, not violation).

## Diagnosis

- Existing "e2e" (`test_cli.py`) = in-process `cli.main()` with faked
  providers; real subprocess plumbing untested.
- No pytest markers, no live tier, no HTTP-level tests.
- Coverage ratchet sat at 74 with measured baseline ~75 (the ceiling
  the fake-based suite could reach).
- Environment: `sshd` initially absent; installed openssh-server
  (OpenSSH_10.2p1). Verified non-root sshd works on a high port with a
  tmp-dir config (`StrictModes no`) before writing any fixtures —
  rehearsed the whole flow with hand-run sshd + ssh + git ls-remote.

## Change

New files:

- `tests/sshd_server.py` — `find_sshd` (injectable lookup + sbin
  fallbacks), `sshd_skip_reason` (linux-only gate),
  `LoopbackSSHD.start()` (ephemeral port, host/client/wrong keygen via
  ssh-keygen, authorized_keys, ForceCommand script, `-t` config check,
  `-D -e -E log` spawn, readiness poll with log-tail diagnostics,
  `stop()`), `banner_script` (GitHub-style greeting, configurable exit
  code), `git_service_script` (serves one bare repo by name via
  SSH_ORIGINAL_COMMAND, refuses others exit 128), `seed_bare_repo`.
- `tests/test_e2e_sshd.py` — 11 tests, `e2e` marker, module-skip when
  sshd unavailable: real-handshake success (exit 1 + banner →
  authenticated + username), denied, unreachable (closed port),
  `identify_user`, ls-remote granted/denied/missing,
  `discover_repositories` end-to-end, CLI as separate process (`--json
  -`, exit 0, validation JSON asserted) and in-process `cli.main()`.
- `tests/test_sshd_server_helper.py` — 13 tests for the gating itself
  (absence case testable without sshd, per AGENTS.md injectability
  rule) + template shapes.
- `tests/test_org_api_http.py` — 18 tests over real local aiohttp
  TestServer (GitHub org API wire headers/URL/JSON, retry loop once
  over real transport, `_fetch_json` error paths, Gitea-family helper,
  no-token gates, Gitee v5 endpoint pin).
- `tests/test_live_smoke.py` — 3 tests, `live` marker, double-gated
  (addopts deselection + `KEYCHECKER_LIVE_TESTS=1` + TCP prechecks).

Changed:

- `pyproject.toml` — `markers` (e2e, live), `addopts = ["-m", "not
  live"]`, coverage ratchet 74 → 80.
- `.github/workflows/ci.yml` — Linux leg installs + verifies sshd;
  new opt-in `live-smoke` job (schedule/workflow_dispatch only);
  `workflow_dispatch` trigger added.
- `CONTRIBUTING.md` — test conventions rewritten around four tiers.

## Commands

```
sudo apt-get install -y openssh-server
# manual rehearsal (sshd_config w/ ForceCommand, Port 2299/2301)
/usr/sbin/sshd -D -e -f $D/sshd_config -E $D/sshd.log &
ssh -i userkey -p 2299 … aidc@127.0.0.1          # Hi e2euser! … EXIT=1
ssh -i wrongkey …                                  # Permission denied (publickey). EXIT=255
GIT_SSH_COMMAND="ssh -i userkey …" git ls-remote ssh://aidc@127.0.0.1:2301/x.git
.venv/bin/pytest tests/test_sshd_server_helper.py tests/test_org_api_http.py   # 31 passed, 1 skipped
.venv/bin/pytest tests/test_e2e_sshd.py -v                                     # 11 passed in 2.6s
KEYCHECKER_LIVE_TESTS=1 .venv/bin/pytest tests/test_live_smoke.py -m live -v   # 2 passed, 1 skipped
.venv/bin/pytest -v tests/ --cov=keychecker --cov-report=term-missing          # 441 passed; 81.85% ≥ 80
.venv/bin/pytest tests/ --cov=keychecker -m "not e2e"                          # 81.57% (worst-case leg)
.venv/bin/ruff format tests/ && .venv/bin/ruff check tests/ && .venv/bin/mypy keychecker/ tests/
```

## Verification

- All tiers green locally; live tier verified against real
  github.com/gitlab.com from this machine (2 passed in 2.2s).
- Gating verified three ways: default run deselects live; forced
  `-m live` without env skips; `-m "not e2e"` simulates mac/win legs.
- ruff format/check clean, mypy clean (53 files), coverage floor
  raised with measured justification.

## Notes

- **Review record** (`aidc-review-record` unavailable in this container —
  outcome recorded here per the AGENTS.md review-gate intent): fresh-eyes
  subagent review found 2 MUST-fix (CHANGELOG claimed Gitee over the HTTP
  wire — false, Gitee is endpoint-pinned via capture-fake while its
  transport helper `_fetch_json` carries the wire coverage;
  DETAILED_CHANGELOG said 18 HTTP tests — actual 19) — both fixed.
  MINORs taken: `sshd_skip_reason` now also checks `ssh`/`ssh-keygen`/
  `git`; e2e fixtures `pytest.skip` (not ERROR) when sshd cannot start
  (e.g. missing `/run/sshd` on rootless containers). NITs taken:
  provider sessions closed via fixture teardown; `start()` guard
  contract covered by a helper test. NITs declined with reason:
  `User-Agent: KeyChecker/1.0.0` pin is faithful to a pre-existing
  production constant (`github.py` hardcodes it — flagged for a future
  change, not silently "fixed" here); env-gated seed test documented in
  its own skip reason; adjacent stale coverage comment pre-existing.
  All gates re-run after the fixes: ruff + mypy clean, 443 passed /
  1 skipped / 3 deselected, coverage 81.85% ≥ 80, aidc-scan clean,
  ci.yml YAML-valid.
- sshd runs as the current user — no sudo anywhere in fixtures. Tier
  is deliberately linux-only; macOS gates sshd behind Remote Login,
  Windows OpenSSH server needs an admin service.
- Early fixture draft had a bug: `Port {cls._pick_port()}` inside the
  config join + a rewrite — replaced with a single authoritative write
  (port picked first). `banner_script` initially had the greeting as
  two separate list elements (implicit-concatenation trap) — caught by
  the helper test asserting the greeting is one shell line.
- aiohttp 3.14 API drift: `TestServer.start()` → `start_server()`;
  string app keys deprecated (NotAppKeyWarning); mutating Application
  state post-start deprecated → behavior holder dict owned by fixture.
- Follow-ups (not done here): `_is_public_repo` HTTPS probe could get
  the same loopback treatment; GitHubEnterprise "API disabled"
  guarantee could gain a no-outbound-request assertion.
