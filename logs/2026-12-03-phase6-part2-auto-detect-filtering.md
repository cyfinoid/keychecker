# 2026-12-03 — Phase 6 part 2 (PLAN): auto-detect, public filtering, SSH config, enterprise, platform decisions

## Target

- 6.2 public-repo filtering · 6.4 server-type auto-detect · 6.5 cloud
  platform decisions · 6.6 enterprise scope · 6.8 SSH config support

## Change

- 6.4: bare `--server HOST` → type `auto` at parse; CLI probes one SSH
  connection and classifies via `detect_server_type` (gitlab → gitea →
  bitbucket → github → generic — order matters, Gitea's greeting contains
  GitHub's "Hi " signature); unreachable → generic fallback.
- 6.2: `ServerConfig.https_base` on 5 SaaS providers; base
  `_is_public_repo` = anonymous HTTPS `git ls-remote` with
  `GIT_TERMINAL_PROMPT=0`/`GIT_ASKPASS=echo`; public repos skipped into
  `public_repositories_skipped` unless `--include-public`; fail-open on
  probe errors.
- 6.8: `--use-ssh-config` → `ServerConfig.use_ssh_config` → `-F /dev/null`
  omitted from both SSH invocation paths; host-key posture unchanged.
- 6.6: `BitbucketSelfHostedProvider` + `AzureDevOpsSelfHostedProvider`;
  `bitbucket`/`azuredevops` join CUSTOM_PROVIDER_TYPES + cli types; ADO
  repo URL config-driven (SaaS URL byte-identical).
- 6.5: GCSR End of Sale CONFIRMED via official migration docs → no
  provider; AWS CodeCommit closure notice NOT verifiable on the FAQ/
  welcome pages → documented unverified + custom-server recipe.

## Incident

An edit pasted `BitbucketSelfHostedProvider` into azuredevops.py and a
follow-up span removal deleted ADO's `test_repository_access` — abstract
fallout produced 29 failures instantly; repaired, and ADO's restored
method is config-driven with SaaS URL unchanged.

## Commands

    pytest tests/ -q --cov=keychecker   # 383 passed, 80% (floor 74)
    ruff check / format; mypy keychecker/; aidc-scan

## Verification

- All gates clean. Fresh-eyes review: 2 REAL fixed (total_attempts
  double-count for skipped public repos — bump removed, assertions
  added; GIT_SSH_COMMAND E501 reflow) + MINORs addressed (display-name
  dedupe when explicit and auto-detected specs collide;
  --use-ssh-config doc accuracy — argv User/Port always override; human
  output now shows "Public repositories skipped: N"). 383 passed
  post-fix; review record refreshed per AGENTS.md.
- Auto-detect e2e: gitea banner → `gitea-barehost.internal` result key;
  unreachable → `generic-downhost.internal` + exit 2.
- Public filtering: skipped/kept/include-public/no-https-base matrix.

## Notes

- ADO v3 URL shape still carries the pending-verification comment
  (Microsoft docs) from Phase 1.
- Tests taught the harness lessons again: asyncio-run-in-async-test →
  sync test functions for CLI e2e; fake session `env` capture needed for
  GIT_SSH_COMMAND assertions.
