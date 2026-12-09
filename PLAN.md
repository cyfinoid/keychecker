# KeyChecker — Improvement Plan

_Created 2026-12-03 from a full-project review (code, tests, CI, packaging,
docs). Every item below was reviewed and accepted by the maintainer._

**STATUS 2026-12-04: ALL PHASES IMPLEMENTED.** Version bumped to 1.8.0
(single upgrade per the execution model). 399 tests, 80% branch
coverage; all gates clean at release. This file remains as the
implementation record.

The plan is organized into 8 phases with explicit sequencing so that risky
work (the architecture refactor) happens only after a test safety net exists.

**Execution model (maintainer decision, 2026-12-03):** everything lands under
**a single version upgrade** at the end (suggested **1.8.0** — minor bump;
the work includes features). Work is incremental: the agent implements one
coherent task group at a time, the maintainer reviews and signs each commit
(`git commit -S`), then the next group starts. The version bump and
promotion of `[Unreleased]` changelog entries happen as the final commit
set via `scripts/version.sh`.

---

## Ground rules (apply to every phase)

1. **Tests**: every new/changed line ships with tests covering the happy
   path, edge cases, and error handling. Coverage of changed lines confirmed
   via the coverage tooling introduced in Phase 2.
2. **Changelogs**: one bullet in `CHANGELOG.md` under `[Unreleased]`; dated
   long-form entry (what/why/how/commands/verification) in
   `DETAILED_CHANGELOG.md`, newest first.
3. **Session log**: each working session writes `logs/YYYY-MM-DD-<slug>.md`
   (symptom → diagnosis → change → commands → verification → notes).
4. **Gates before "done"**: `./scripts/test.sh` green, `aidc-scan` clean
   (fix or flag everything above LOW), `aidc-review-record` after a
   self-review of the full diff.
5. **Fresh-eyes review**: Phases 3–6 each get an independent subagent review
   of the diff against the repo checklist before merge.
6. **Behavior preservation**: Phase 4 must not change any output (human,
   CSV, JSON) or exit codes. Phase 3's suite plus output-equality checks
   enforce this.

---

## Phase 1 — Correctness fixes & documentation rot

Small, low-risk, immediately valuable. Ships as one commit set.

**Status: implemented 2026-12-03 — commit hashes pending maintainer
signature. Fresh-eyes review findings fixed (known_hosts non-persistence,
bandit B108, changelog/doc accuracy).**

| # | Task | Files | Notes |
|---|------|-------|-------|
| 1.1 | Quote `private_key_path` with `shlex.quote()` in the `GIT_SSH_COMMAND` f-string; add regression test with a key path containing spaces | `keychecker/plugins/base.py:484`, `tests/test_custom_server.py` | Paths with spaces/metacharacters currently break repo discovery |
| 1.2 | Make the test suite hermetic: stop depending on the gitignored `test_keys/` dir; generate deterministic fixture keys in-test (cryptography, session-scoped fixtures, tempfile 0600) | `tests/test_json_output.py:16`, `tests/test_custom_server.py:36`, `tests/test_cli.py:32`, new `tests/conftest.py` | `test_keys/` is untracked (`.gitignore:145`) — suite is broken on a fresh clone today |
| 1.3 | Update `examples/demo.py` to current CLI flags (`--discovery`, not `--discover-repos`/`--wordlist`); fix step numbering; write the demo key with mode 0600 | `examples/demo.py` | Doc rot + temp-file permissions |
| 1.4 | Create `CONTRIBUTING.md` (setup, workflow, conventions: tests, changelogs, aidc-scan, session logs) | new `CONTRIBUTING.md` | README links it today — broken link |
| 1.5 | Create `docs/security.md`: threat model, private-key handling (in-memory only, never logged), the `StrictHostKeyChecking=no` / `UserKnownHostsFile=/dev/null` MITM tradeoff (intentional for a scanner — make it explicit), scanner matrix | new `docs/security.md` | `.github/workflows/sbom.yml:6` already references this path; README Security Notes gets a short callout + link |
| 1.6 | README fixes: project-structure tree (docs/ now actually exists), drop the stale "OIDC Publication" roadmap item (trusted publishing already shipped in 1.7.0), fix any other drift found | `Readme.md` | |
| 1.7 | Azure DevOps repo URL: docstring says `v3/{org}/{project}/{repo}` (3 segments) but code builds `v3/{owner}/{repo}` (2 segments). Verify the correct ADO SSH URL format against a source, fix code or docstring, add a test | `keychecker/plugins/azuredevops.py:103-105` | Lookup-table rule: verify against a source, not memory |

**Acceptance**: fresh `git clone` → `./scripts/setup-dev.sh` → `pytest` all
green with no `test_keys/` present; README/docs links resolve.

---

## Phase 2 — Hygiene & tooling honesty

**Status: implemented 2026-12-03 — commit hashes pending maintainer
signature. Coverage baseline 49.64% → 50.59% after dead-code removal;
`fail_under = 49` ratchet wired into scripts/test.sh + CI.**

Shrinks the surface before any refactor touches it.

| # | Task | Files | Notes |
|---|------|-------|-------|
| 2.1 | Drop the unused `asyncssh` dependency (declared but never imported) | `pyproject.toml`, `requirements.txt`, `uv.lock` | Re-lock with pinned uv |
| 2.2 | Delete dead code: `ServerValidator.validate_servers` / `add_provider` / `get_supported_servers`; `GitHubProvider.get_user_public_repositories` / `enhanced_organization_discovery` / `get_repository_insights` (`github.py:364-450`); `requires_repo_path` branches in `utils/output.py` (no provider ever sets it); vestigial `HAS_TQDM` / `HAS_AIOHTTP` guards (both packages are hard deps — import directly) | `keychecker/core/server_validator.py:124-130,178-214`, `keychecker/plugins/github.py`, `keychecker/utils/output.py`, `keychecker/plugins/base.py:19-24`, `keychecker/plugins/github.py:16-21` | |
| 2.3 | Real coverage tooling: add `pytest-cov` to dev extras; `[tool.coverage.run] branch=true, source=keychecker`; `[tool.coverage.report]` with `fail_under` set to the measured baseline (ratchet upward over time); `scripts/test.sh` actually passes `--cov`; CI publishes coverage | `pyproject.toml`, `scripts/test.sh:67`, `.github/workflows/ci.yml` | test.sh says "with coverage" today but runs bare pytest — misleading |
| 2.4 | Stop committing generated SBOMs (`sbom/` ≈ 1.2 MB); generate in CI (`sbom.yml`) as artifacts and attach to GitHub releases instead. The aidc scripts already honor `AIDC_SBOM_DIR`, so no script changes needed — update release-prep docs and remove tracked files | `sbom/`, `.github/workflows/sbom.yml`, release-prep docs | Current flow intentionally regenerates sbom/ at release prep; moving to artifacts keeps releases auditable without repo bloat. Confirm history doesn't need rewrite (files simply vanish from HEAD). |
| 2.5 | Dev-dependency duplication: `[project.optional-dependencies].dev` and `[dependency-groups].dev` are identical lists (and requirements.txt repeats dev deps). Keep `[dependency-groups]` as the single source (uv/CI path), drop the extras block unless something installs `keychecker[dev]` — verify `scripts/setup-dev.sh` first | `pyproject.toml`, `requirements.txt`, `scripts/setup-dev.sh` | |

**Acceptance**: `grep -r asyncssh` clean; dead symbols gone (mypy/ruff
confirm no references); `./scripts/test.sh` prints a real coverage table.

---

## Phase 3 — Test safety net (before any refactor)

**Status: implemented 2026-12-03 — commit hashes pending maintainer
signature. 162 → 303 tests; coverage 50.59% → 75% (`fail_under` 74).
Caught 2 real bugs: SSH exit-0 coercion (`base.py`) and exit-code
precedence swallowing the security finding (4) (cli.py) — both fixed.**

16 of 19 built-in providers currently have zero tests. The architecture
refactor in Phase 4 rewrites their shared code paths — that must not happen
unguarded. Lands as its own commit set between Phases 2 and 4.

| # | Task | Files | Notes |
|---|------|-------|-------|
| 3.1 | Banner-driven unit tests for all 16 untested providers (bitbucket, codeberg, huggingface, assembla, azuredevops, boltic, dataops, framagit, gitverse, launchpad, notabug, sourcehut, coding, codeup, gitee, gitflic): success/unreachable/denied/username-extraction per provider's real banner, using the existing faked-SSH pattern (monkeypatch the provider's SSH runner; see `tests/test_custom_server.py:361-381` for the argv-capture approach) | new `tests/test_providers.py` (or per-provider files) | Hermetic — no network |
| 3.2 | `utils/output.py` module tests: human-readable key analysis, validation-results, and repository-discovery formatting paths | new `tests/test_output.py` | Only `build_csv_row` + two snippets are tested today |
| 3.3 | `base.py` internals: macOS `UseKeychain` branch (parametrize `_IS_MACOS`), `_run_git_ls_remote` env construction (incl. Phase 1's quoting) | extend `tests/test_custom_server.py` or new file | |
| 3.4 | E2E of the default-provider validation path (`run_analysis` with `DEFAULT_PROVIDERS`, providers faked) — today CLI e2e only covers `--no-validate` and fake custom servers | `tests/test_cli.py` | |
| 3.5 | Record measured coverage as the Phase 2 `fail_under` baseline | `pyproject.toml` | |

**Acceptance**: every `keychecker/plugins/*.py` module has its
`validate_key` / `identify_user` behavior exercised; coverage report stable.

---

## Phase 4 — Architecture refactor (behavior-preserving)

**Status: implemented 2026-12-03 — commit hashes pending maintainer
signature. Registry + template method + URL adoption + heuristic dedup;
net −1,065 lines; goldens and `--help` byte-identical; 321 tests green.**

The big one. Must be gated by Phase 3's suite + output-equality checks.

| # | Task | Files | Notes |
|---|------|-------|-------|
| 4.1 | **Provider registry as single source of truth**: declarative `name → (class, host, login_user, capabilities)` (capabilities: username-extraction vs key-confirmation; org-discovery support; default-vs-optional). Derive `cli.ALL_PROVIDERS`, `DEFAULT_PROVIDERS`, `--validate` choices/help, and `ServerValidator`'s 19-entry dict from it; extend the existing lockstep test (`tests/test_custom_server.py:162-166`) to enforce registry ↔ CLI ↔ validator consistency; optionally add `scripts/gen-provider-table.py` to regenerate the README table | new `keychecker/plugins/registry.py`, `keychecker/cli.py:20-50`, `keychecker/core/server_validator.py:61-122`, `Readme.md` | Adding a provider currently touches 5 places; after this it touches 1 |
| 4.2 | **`validate_key` template method**: promote generic.py's centralized unreachable/denied pattern lists into `BaseGitProvider`; providers declare only success patterns + banner quirks. Keep genuine per-provider overrides (github, GHE, self-hosted variants) | `keychecker/plugins/base.py`, `keychecker/plugins/generic.py`, all 19 provider files | ~40 lines copy-pasted × 19 today |
| 4.3 | **Adopt `build_repo_url()` everywhere**: replace hardcoded `git@host:...` strings (15+ providers); the Azure DevOps `v3/...` path shape handled via a helper parameter or override | all provider files | |
| 4.4 | Deduplicate the heuristic org-discovery logic shared verbatim between `github.py:175-225` and `huggingface.py:128-174` into a base helper | `keychecker/plugins/{github,huggingface}.py` | |
| 4.5 | Output-equality harness: golden JSON/CSV/human outputs for faked scenarios, compared byte-for-byte before/after the refactor | new `tests/test_output_golden.py` | The behavior-preservation gate |

**Acceptance**: Phase 3 suite + golden outputs green; `--help` text
consistent; no JSON schema changes.

---

## Phase 5 — Organization discovery

**Status: implemented 2026-12-03 — commit hashes pending maintainer
signature. Endpoint verification FALSIFIED the plan's public-API
assumption (Gitea-family orgs return 401 unauthenticated; notabug API
disabled) → shipped capability metadata + token-gated clients
(--gitea-token/--codeberg-token/--gitee-token) + honest JSON reporting +
schema_version=1. 338 tests.**

Resolve the 28 "TODO: implement organization discovery" stubs honestly:
implement where a public API genuinely allows, document the rest as explicit
capability metadata instead of silently returning `[]`.

| # | Task | Notes |
|---|------|-------|
| 5.1 | Registry gains an `org_discovery` capability (`none \| api \| token-required`), so JSON output can report "org discovery: not supported for provider X" instead of an empty list | Builds on 4.1 |
| 5.2 | Implement API-based org discovery for the Gitea/Forgejo family (`codeberg`, `gitea`, `notabug`: `GET /api/v1/users/{username}/orgs` is public) and Gitee (`GET /api/v5/users/{username}/orgs`) — **verify each endpoint against provider docs before coding** (lookup-table rule) | aiohttp, reuse the GitHub provider's session pattern |
| 5.3 | GitLab-family and others where membership APIs require auth: document the limitation in README's Supported Servers table + `docs/security.md`; replace bare `return []` TODOs with capability-driven responses | TODO count for org discovery → 0 |
| 5.4 | Tests: aiohttp fakes for each implemented provider; update `tests/test_org_and_parallel.py`; JSON schema documented | |
| 5.5 | **`schema_version` in `--json`** (promoted from backlog): emit an explicit JSON schema version alongside `keychecker_version` so consumers can track the contract; document the schema | Ships with this phase's JSON contract changes — the first schema-evolution risk arrives versioned |

**Acceptance**: no silent-empty org discovery; every provider either
discovers, or reports *why not* in JSON; `--json` output carries a
`schema_version` field (5.5).

---

## Phase 6 — Discovery features

**Status: COMPLETE 2026-12-03 — 6.1 rate limits ✅, 6.2 public-repo
filtering ✅, 6.3 smart wordlists ✅, 6.4 server auto-detect ✅, 6.5
cloud decisions ✅ (GCSR End-of-Sale verified; CodeCommit unverifiable →
documented recipe), 6.6 enterprise types ✅ (bitbucket/azuredevops),
6.7 bundled wordlist ✅, 6.8 SSH config ✅. 383 tests, 80% coverage.**

All four are existing roadmap items. Each ships with: flag + help text,
README section, tests, JSON fields.

| # | Feature | Design notes |
|---|---------|--------------|
| 6.1 | **Rate-limit awareness** (GitHub API): handle 403/429 with `Retry-After` / `x-ratelimit-reset` headers; bounded exponential backoff; results gain a `rate_limited` status surfaced in output/JSON; token-less users told how to raise limits | Smallest feature; ship first |
| 6.2 | **Public-repository filtering** during discovery: skip repos readable without the key (anonymous probe + cache) so brute-force effort isn't wasted on public repos; `--include-public` to opt out | Design note required: anonymous probes add latency; default ON per roadmap intent, flag restores old behavior |
| 6.3 | **Intelligent wordlists**: `--smart-wordlist` generates candidates from discovered usernames/orgs (`{org}-site`, `{org}-docs`, `backup`, `dev`, `staging`, `internal`, …); merges + dedupes with `--discovery` file; ships a small built-in seed list | Composes with 6.2 |
| 6.4 | **Server-type auto-detection**: `--server host[:port]` without `TYPE@` connects, fingerprints the banner (GitHub/GitLab/Gitea signatures), picks the parser, falls back to `generic`; detected type reported in results/JSON. Also probe **capabilities** (which banner/API behaviors the server responds to) — closes the roadmap's "type *and capabilities*" half | Natural completion of custom-server support; depends on banner knowledge centralized by 4.2 |
| 6.5 | **Cloud-platform decision** (roadmap gap): verify the current status of AWS CodeCommit and Google Cloud Source Repositories against official sources (both reported closed to new customers in 2024 — confirm before coding); then either implement providers or record an explicit documented rejection in README/docs | Lookup-table rule: official docs, not memory |
| 6.6 | **Enterprise-platform scope** (roadmap gap): GitHub Enterprise is covered (custom `github` type, v1.7.0); evaluate Bitbucket Data Center and Azure DevOps Server against the existing `generic` parser — add dedicated TYPE parsers only if their banners actually differ | Turns the vague "enterprise platforms" roadmap item into a scoped decision |
| 6.7 | **Bundled default wordlist** (promoted from backlog): ship a curated repo-name seed list so `--discovery` works without a user-supplied file; composes with `--smart-wordlist` (6.3) | Packaging: include the data file in sdist/wheel (`MANIFEST.in`, package data) |
| 6.8 | **SSH config / proxy support** (promoted from backlog): honor `~/.ssh/config` hosts and ProxyJump/ProxyCommand for custom targets (enterprise environments); opt-in flag so behavior doesn't change by surprise | Touches `_run_ssh_command` / `GIT_SSH_COMMAND` construction in `base.py` — after Phase 3 tests and 4.2 exist |

**Acceptance**: each feature covered end-to-end with fakes; JSON schema
additions documented in README.

---

## Roadmap reconciliation (2026-12-03 audit)

Disposition of every item in `Readme.md`'s Roadmap section, audited against
this plan after the initial review:

| Roadmap item | Disposition |
|---|---|
| Self-hosted environments | ✅ shipped v1.7.0 (`--server`/`--servers-file`) |
| Arbitrary hosts | ✅ shipped v1.7.0 (`generic` type) |
| Host discovery — type + capabilities | ⚠️ type → Phase 6.4; **capabilities half was missing** → added to 6.4 |
| Cloud platforms: Azure DevOps | ✅ provider shipped |
| Cloud platforms: AWS CodeCommit | ❌ **missing from plan** → Phase 6.5 (implement or document rejection) |
| Cloud platforms: Google Cloud Source Repositories | ❌ **missing from plan** → Phase 6.5 |
| Enterprise platforms | ⚠️ vague → scoped in Phase 6.6 |
| Public repository filtering | ✅ Phase 6.2 |
| Intelligent wordlists | ✅ Phase 6.3 |
| Rate limit awareness | ✅ Phase 6.1 |
| OIDC publication | ✅ shipped v1.7.0 (stale README item removed in Phase 1) |

Phase 1's README reconciliation uses this table as the source of truth.

## Backlog promotion record (2026-12-03)

The six items proposed in the 2026-12-03 follow-up audit were all promoted
into the schedule (maintainer decision, same day):

| Backlog item | Now scheduled as |
|---|---|
| FIDO2/sk key support | Phase 8.1 |
| PuTTY PPK format | Phase 8.2 |
| Batch/directory mode | Phase 8.3 |
| Bundled default wordlist | Phase 6.7 |
| `schema_version` in `--json` | Phase 5.5 |
| SSH config / proxy support | Phase 6.8 |

---

## Phase 7 — CI & contributor tooling (continuous, no release dependency)

**Status: implemented 2026-12-03 — commit hashes pending maintainer
signature. 3-OS × 4-Python CI matrix + weekly schedule; mypy covers
tests/ (overrides documented); ruff pre-commit hooks pinned to the
matching toolchain version; 7.4 verified as already active.**

| # | Task | Notes |
|---|------|-------|
| 7.1 | Add `windows-latest` + `macos-latest` to the CI test matrix | Classifier claims `OS Independent`; the macOS-only `UseKeychain` branch is currently never exercised anywhere |
| 7.2 | Add `.pre-commit-config.yaml` (ruff format + ruff check; minimal); document in CONTRIBUTING.md | Local feedback loop for contributors |
| 7.3 | Extend mypy to `tests/` (incremental; start with annotated modules) | CI runs mypy on `keychecker/` only today |
| 7.4 | Coverage gate in CI from Phase 2's config (`fail_under` ratchet) | |
| 7.5 | Optional: weekly scheduled full-CI run (osv-scanner + scorecard already have crons) | |

---

## Phase 8 — Key-format coverage & batch workflow

**Status: implemented 2026-12-03 — commit hashes pending maintainer
signature. FIDO2/sk structural analysis + validation unblocked; PPK
v2/v3 analysis with explicit validation skip; batch/directory mode with
combined JSON + exit aggregation. 398 tests, 80% coverage.**

The three largest backlog promotions land here. Executes after Phase 6 —
see the sequencing graph for why.

| # | Task | Notes |
|---|------|-------|
| 8.1 | **FIDO2/sk key support** (verified correctness bug): structural parsing of `sk-ssh-ed25519@openssh.com` and `sk-ecdsa-sha2-nistp256@openssh.com` private keys — key type, application string, public-part fingerprint — mirroring the existing encrypted-key structural path. Stop the generic `except Exception` from masking `UnsupportedAlgorithm`; let server validation proceed (`ssh -i` handles sk keys natively); security output marks sk keys hardware-backed | `keychecker/core/key_analyzer.py`; today cryptography 50.0.2 raises `UnsupportedAlgorithm` (`serialization/ssh.py:616,642` of the installed wheel). Independent of Phase 4 — may be pulled forward into any earlier release; it is the only scheduled item fixing a live bug |
| 8.2 | **PuTTY PPK format**: parse PPK v2/v3 (`.ppk`), common on Windows hosts. `cryptography` cannot read PPK — a dedicated reader produces the standard analysis dict; for server validation, convert in-memory to OpenSSH format via a 0600 temp file (ssh consumes OpenSSH, not PPK) or skip validation with an explicit note | New `keychecker/core/ppk_parser.py`; larger effort — ship separately from 8.1 |
| 8.3 | **Batch/directory mode**: `keychecker dir/` (plus multi-file arguments) with parallel analysis/validation, one combined JSON/CSV report, per-key error isolation, and an explicit exit-code aggregation policy for mixed-result runs | Lands after Phase 6 so it composes with public filtering (6.2) and smart/bundled wordlists (6.3/6.7); design note required for exit codes with mixed results |

**Acceptance**: sk keys and PPK files reach analysis/validation parity with
OpenSSH/PEM keys (or fail with explicit, actionable messages); batch mode
processes a directory in one run with a single combined report; every new
format and flag covered by tests under the Phase 2 coverage tooling.

---

## Sequencing & dependency graph

```
Phase 1 ──► Phase 2 ──► Phase 3 ──► Phase 4 ──► Phase 5 ──► Phase 6 ──► Phase 8 ──► version bump
                           (safety                  │
                            net)                    └──► 6.4 auto-detect
Phase 7 items land independently at any time (7.4 after 2.3; 7.2 after 1.4)
All phases land as incremental signed commits; ONE version upgrade
(suggested 1.8.0) closes the effort.
```

Key ordering rationale:
- **Phase 3 before Phase 4**: refactoring the shared `validate_key` code path
  across 19 providers without tests is how regressions ship.
- **Phase 2.2 (dead-code removal) before Phase 4**: never refactor dead paths.
- **Phase 4.1 (registry) before Phase 5**: org-discovery capability metadata
  lives in the registry.
- **Phase 4.2 (template method) before 6.4**: auto-detection reuses the
  centralized banner-pattern knowledge.
- **Phase 6 before Phase 8**: batch mode (8.3) composes with the discovery
  features (public filtering 6.2, smart/bundled wordlists 6.3/6.7) and lands
  on the post-refactor CLI.
- **8.1 (sk keys) is pull-forward eligible**: it depends only on Phase 3's
  test patterns and Phase 2's coverage tooling, not on the refactor — if it
  gets prioritized, it can move earlier in the commit sequence. It remains
  the only scheduled item fixing a live correctness bug.

## Progress tracking

Check tasks off in this file as phases land (`[ ]` → `[x]`) and note the
PR/commit under each phase heading. This plan supersedes the "Roadmap"
section in `Readme.md`; once Phases 5–6 land, the README roadmap section
should be slimmed to point here.
