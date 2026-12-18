# Changelog

All notable changes to this project are documented here.
Format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

Keep this file high-level: one bullet per user-visible change, grouped under the
right heading. Record the blow-by-blow detail (commands, diffs, reasoning) in
`DETAILED_CHANGELOG.md` instead.

## [Unreleased]

### Added

- GitHub commit-signing key check: when GitHub is validated, KeyChecker
  now queries the public `GET /users/{username}/ssh_signing_keys`
  endpoint and reports whether the key is registered as a signing key
  for signed commits (a separate list from SSH authentication keys —
  signing-only keys fail SSH auth yet can still sign commits). Username
  is taken from the SSH banner, the new `--github-user` flag (for
  signing-only keys), or `GET /user` when `--github-token` is set.
  Results appear under `GitHub Commit Signing:` in human output and as
  the top-level `github_signing_key` object in `--json`; the check is
  fail-soft and GitHub Enterprise targets report `not checked`.

- End-to-end test tiers closing the biggest coverage gap: a loopback
  sshd tier (`tests/test_e2e_sshd.py`) drives real `ssh`/`git`
  subprocesses — the public-key handshake, GitHub-style "success banner
  but exit 1" classification, `git ls-remote` repository discovery and
  full CLI subprocess runs — against a real sshd on 127.0.0.1 (linux,
  skips with a reason where sshd is absent); a real-HTTP tier
  (`tests/test_org_api_http.py`) exercises GitHub and Gitea-family org
  discovery over an in-process aiohttp server (wire headers, URL
  construction, JSON parsing — previously only faked) and pins Gitee's
  v5 endpoint/auth scheme; and opt-in live
  smoke tests (`tests/test_live_smoke.py`, `-m live`, deselected by
  default) verify real github.com/gitlab.com banner classification,
  run in CI weekly and on manual dispatch.

### Changed

- Pinned build tool `uv` bumped 0.13.4 → 0.13.13 in
  `requirements-uv.txt` (within the pyproject range
  `>=0.13.0,<0.14.0`), with regenerated PyPI SHA-256 hashes
  (19 wheels/sdists). Hash-verified install verified via
  `pip install --require-hashes --dry-run`; `pip-audit` on the file:
  no known vulnerabilities. Supersedes Dependabot PR #65.

- All dependencies upgraded in one pass (`uv lock --upgrade`): runtime
  deps cryptography 50.0.2 → 51.0.1, aiohttp 3.14.4 → 3.14.5, tqdm
  already at 4.70.1 (latest); ~25 dev/tooling packages updated
  (pytest 9.2.0, ruff 0.17.6, mypy 2.4.1, virtualenv 21.17.1,
  pre-commit chain, etc.). All three runtime deps verified as latest
  on PyPI and clean against OSV; full test suite, ruff, mypy and
  coverage (82%) pass on the upgraded set.

- Minimum supported Python raised 3.10 → 3.11 (CI matrix, classifiers,
  ruff/mypy targets, docs). This removes the only vulnerable dependency
  resolution: filelock 4.1.0 (CVE-2026-144395 / GHSA-22wc-j8c9-7gxg,
  fixed in 4.3.0) was the newest version installable on Python 3.10;
  on 3.11+ the lock resolves to the patched filelock 4.4.1. filelock
  is a dev-only transitive dependency (pre-commit/virtualenv) and was
  never shipped to runtime users.

- Coverage ratchet raised 74% → 80% (measured baseline ~81.6% worst-case
  leg, ~81.9% on linux) and pytest `markers` registered with `live`
  deselected via `addopts`; CI installs sshd on the Linux leg so the
  e2e tier cannot silently skip; CONTRIBUTING.md documents the four
  test tiers and how to run each.

- `Readme.md` updated with v1.8.0 release details: a new "Latest Release:
  v1.8.0" section (version + date, Python requirement, What's New
  highlights, changelog link) near the top; the Roadmap now states the
  eight-phase PLAN shipped as v1.8.0 (previously described as "upcoming")
  with the Phases 4–6 bullet flipped to ✅; stale `1.0.2` version examples
  moved into the 1.8.x lineage; Installation gains a Python 3.10+
  requirement note.

### Deprecated

### Removed

### Fixed

- The `CryptographyDeprecationWarning` from cryptography's own DSA
  deprecation no longer leaks to stderr when analyzing a DSA private
  key. All DSA-touching cryptography calls in the analysis path are
  now warning-safe: the `isinstance`/`key_size` checks in
  `_get_key_info` run under suppression, and `private_key.public_key()`
  is captured alongside the other deprecation warnings (some
  cryptography builds warn on instance access, not just class access).
  DSA keys are still detected and reported as deprecated algorithms.
- Replaced the inline `"passphrase": True` literal in
  `_analyze_encrypted_key` with a named flag so secret-scanning rules
  stop flagging the boolean output field as a hardcoded credential
  (GitHub code scanning alert, false positive).

- CI: the TestPyPI pre-release verification failed with "pipx: 1.6.0" —
  pipx >=1.19 resolves through uv, where pip's `--pre` in `--pip-args` is
  not honored and uv's default index strategy locks each package to the
  first index carrying it (real PyPI), so pipx silently installed the
  latest stable from PyPI instead of the TestPyPI pre-release. The
  pip/pipx/uv install tests now pin the exact uploaded version
  (`keychecker==$VERSION_INPUT`), and the pipx step passes
  `--index-strategy unsafe-best-match`.
- CI: the Windows leg failed because `find_sshd`'s fallback filter
  relies on POSIX exec bits, which `os.access(X_OK)` cannot express on
  Windows (every existing file reports as executable) — the
  non-executable-skip test now runs POSIX-only, and the executability
  check is injectable with two cross-platform tests covering the skip
  logic itself.
- Security: `pip-audit` found 42 known vulnerabilities in the locked dev
  environment (certifi 2026.6.17, filelock 3.32.0, msgpack 1.2.1). The
  lockfile was upgraded (certifi → 2026.11.20, msgpack → 1.2.4, filelock
  → 4.4.1 on Python ≥3.11); `pip-audit --local` is clean again. On
  Python 3.10 the lock keeps filelock 4.1.0 — every patched release
  (≥4.2.1) requires Python ≥3.11 — which is dev-tooling-only
  (virtualenv/python-discovery/cachecontrol), never shipped to users.
- CI: a second Windows failure —
  `test_builtin_fallback_paths_are_absolute_sbin_locations` asserted
  POSIX paths with `os.path.isabs`, which is `ntpath` on Windows and no
  longer reports drive-less `/paths` as absolute (Python 3.13 behavior
  change); the test now asserts with `posixpath.isabs` since the
  fallback constants are POSIX by design.
- CI: the Bandit security-scan job failed on ubuntu-26.04 runners
  because the pinned `PyCQA/bandit-action` v1.0.1 hardcodes setup-python
  3.9, which those runners no longer provide. Re-pinned to upstream main
  (2026-12-01, defaults to Python 3.13) until a tagged release carries
  the fix.
- CodeQL alert #141/#142 (clear-text logging of sensitive information,
  reported twice on PR #66) resolved by removing the last name-heuristic
  sources from the flagged data flow: the private-key loader wrappers
  that carried a password-named parameter (`pwd`, always called with
  `None`) were replaced with direct `cryptography` loader calls, and the
  passphrase boolean-flag locals were renamed (`is_encrypted`,
  `encrypted_flag`) so no password-like identifier exists anywhere on
  the path to the key-analysis output. Output content is unchanged
  (public metadata only: type/bits, fingerprints, derived public key,
  YES/NO passphrase flag).

### Security

## [1.8.0] - 2026-12-04

### Added

- Batch/directory mode (PLAN 8.3): `keychecker ~/keys/` analyzes and
  validates every key file in one run — per-key errors are isolated, the
  combined `--json` document carries `"batch": true`, a per-key `results`
  array and a `summary` with exit-code counts (CSV appends one row per
  key). Exit-code aggregation: highest per-key severity wins
  (4 > 3 > 2 > 1 > 0).
- FIDO2/hardware-backed key support (PLAN 8.1): `sk-ssh-ed25519` and
  `sk-ecdsa-sha2-nistp256` private keys are analyzed structurally (type,
  application, bits, fingerprints, public key line, hardware-backed
  flag) — previously they failed as "unrecognized" and the run aborted
  before server validation, even though `ssh` handles sk keys natively.
- PuTTY PPK support (PLAN 8.2): v2/v3 PPK files are analyzed (key type,
  fingerprints, public key line, encryption, comment) with an explicit
  `validation_skipped` note — `ssh` requires OpenSSH/PEM keys; the
  README documents the `puttygen -O private-openssh` conversion path.
- CI: test matrix now spans Linux/macOS/Windows × Python 3.10–3.13
  (`fail-fast: false`) — exercises the macOS-only `UseKeychain` branch
  and backs the `OS Independent` classifier (PLAN 7.1); a weekly
  scheduled full-CI run lands Monday 03:17 UTC (PLAN 7.5).
- `.pre-commit-config.yaml` (PLAN 7.2): ruff lint + format hooks pinned
  to ruff-pre-commit **v0.16.10** — the same ruff as the dev group and
  CI — with `pre-commit` added to the dev dependency group.

### Changed

- mypy now type-checks `tests/` as well as `keychecker/` (PLAN 7.3):
  `disallow_untyped_defs` relaxed for `tests/*` via pyproject overrides
  while `check_untyped_defs` stays on; local (`scripts/test.sh`) and CI
  lint job both cover it. Test fake idioms adjusted to `setattr` so the
  deeper check passes.

- Server-type auto-detection (PLAN 6.4): `--server HOST` without a TYPE
  probes the SSH banner and classifies the parser (gitlab / gitea /
  bitbucket / github; unreachable hosts fall back to generic). The
  detected type is reflected in result keys and `--verbose` output.
- Public-repository filtering (PLAN 6.2): repositories readable without
  the key (anonymous HTTPS probe on GitHub, GitLab, Gitea, Codeberg,
  Hugging Face) are skipped by default — `--include-public` keeps them.
  `repository_discovery` JSON gains `public_repositories_skipped`.
- SSH config support (PLAN 6.8): `--use-ssh-config` honors
  `~/.ssh/config` (host aliases, ProxyJump/ProxyCommand, per-host users)
  for custom `--server`/`--servers-file` targets; the host-key checking
  posture is unchanged.
- Enterprise targets (PLAN 6.6): `--server` TYPE now also accepts
  `bitbucket` (Bitbucket Data Center) and `azuredevops` (Azure DevOps
  Server) via new self-hosted provider subclasses.

- A bare `--server HOST` (no `TYPE@`) now defaults to auto-detection
  (previously `generic`). Google Cloud Source Repositories is verified
  **End of Sale** (official migration docs) and AWS CodeCommit's closure
  could not be verified — neither ships as a built-in provider; a
  CodeCommit custom-server recipe is documented in the README (PLAN 6.5).

- Rate-limit awareness for GitHub API org discovery (PLAN 6.1): a 403/429
  response with `Retry-After` or `X-RateLimit-Reset` triggers one bounded
  wait-and-retry (wait capped at 60s); persistent limiting is reported
  honestly in `--json` (`"rate_limited": true` plus a note suggesting
  `--github-token`).
- `--smart-wordlist` (PLAN 6.3): augments the repository wordlist with
  candidates generated from the discovered username/organizations
  (acme → acme-backup, acme-docs, acme-internal, …), merged and
  deduplicated after the discovery file.
- Bundled default wordlist (PLAN 6.7): repository discovery works without
  a user-supplied file — `--smart-wordlist` alone probes a packaged seed
  list plus generated candidates; `repository_discovery` results now
  report `wordlist_size`.
- Organization-discovery tokens: `--gitea-token` / `--codeberg-token` /
  `--gitee-token` (or `GITEA_TOKEN` / `CODEBERG_TOKEN` / `GITEE_TOKEN`
  env vars). Live probing (2026-12-03) showed the Gitea/Forgejo-family
  org endpoints return **401 without credentials**, so these tokens are
  required for API-based org discovery on gitea.com, codeberg.org and
  gitee.com; notabug's API is disabled server-side.
- `--json` documents now carry a `schema_version` (currently 1) — key
  automation off it instead of the tool version (PLAN 5.5).
- `organization_discovery` results in `--json` gain
  `org_discovery_capability` ("api" | "heuristic" | "token-required" |
  "none") and `org_discovery_note` — every provider now reports *why*
  auto-discovery did not run instead of silently returning an empty
  list (PLAN 5.1/5.3).
- `PLAN.md`: a phased improvement plan (8 phases — correctness fixes,
  hygiene, provider test safety net, architecture refactor, organization
  discovery, discovery features, key-format coverage and batch mode, CI
  expansion) executed as incremental commits under a single version
  upgrade; supersedes the README roadmap as the working backlog.
- `CONTRIBUTING.md`: setup, workflow, test conventions (hermetic, faked
  network), changelog rules, and provider add-checklist.
- `docs/security.md`: data-handling notes (in-memory key processing, the
  intentional `StrictHostKeyChecking=no` MITM tradeoff, banner/token
  handling), the repository's supply-chain automation matrix, and the
  env-in/exit-code-out SBOM pipeline contract referenced by
  `.github/workflows/sbom.yml`.

- `--org` / `--no-org-discovery` also accept `--smart-wordlist` as the
  repository-discovery source (previously `--discovery` only).
- Honest org-discovery reporting: providers without a capability skip the
  discovery call entirely and `discovery_method` no longer claims
  "heuristic" when auto-discovery never ran (a manual-org run against a
  capability-none provider now reports "manual", not the misleading
  "manual+heuristic").
- The test suite is hermetic: private-key fixtures are generated in-test
  (`tests/conftest.py`, session-scoped, mode 0600). The gitignored
  `test_keys/` directory is no longer required — `pytest` now passes on a
  fresh clone.
- `examples/demo.py` updated to the current CLI (`--validate` /
  `--discovery`; the removed `--discover-repos`/`--wordlist` flags were
  still documented), writes its demo key with 0600 permissions, fixes step
  numbering, and passes ruff.
- `Readme.md` reconciled with reality: Security Notes now disclose the
  disabled host-key verification and link `docs/security.md`; the Roadmap
  section is replaced by shipped/planned status pointing at `PLAN.md`
  (stale "OIDC Publication" item removed — trusted publishing shipped in
  1.7.0); project-structure tree now matches the tree (`docs/` exists).
- Dependency/tooling hygiene: the declared-but-unused `asyncssh`
  dependency is removed; dev tooling is now defined once as a PEP 735
  `[dependency-groups]` dev group (the duplicate
  `[project.optional-dependencies].dev` block is gone — `uv sync`
  installs project + dev tools; `--all-extras` references updated in CI
  and publish workflows; `scripts/setup-dev.sh` simplified);
  `requirements.txt` is trimmed to runtime dependencies.
- Real coverage tooling: `pytest` now runs with `pytest-cov` (branch
  mode) behind a `fail_under` ratchet — enforced in
  `scripts/test.sh` and CI; baseline measured at 49.64% branch coverage
  (16/19 providers still untested — Phase 3 raises it; dead-code removal
  in this release already lifted it to 50.59%). After the Phase 3 safety
  net the floor is raised to 74 (75% branch coverage, 303 tests).
- Generated SBOMs are no longer committed: `sbom/` (~1.2 MB of
  regenerable CycloneDX/SPDX JSON) removed from git and gitignored;
  `sbom.yml` already uploads them as workflow artifacts. Policy documented
  in `docs/security.md`.
- Architecture refactor (PLAN Phase 4), behavior-preserving — net
  −1,065 lines while adding the registry and a golden-output harness:
  a declarative provider registry (`keychecker/plugins/registry.py`) is
  the single source of truth for the provider list, defaults, and
  classes (CLI lists and `ServerValidator` derive from it; adding a
  provider now touches the plugin module + one registry row); the shared
  `validate_key` decision tree (success → denied → unreachable →
  nonzero-exit) moved into `BaseGitProvider` — providers keep only their
  banner success logic via `_match_success` / `_SUCCESS_PATTERNS`; every
  provider builds its ls-remote URL through `build_repo_url` (new
  `path_template` / `login_user` parameters cover Launchpad's no-`.git`,
  SourceHut's `~owner`, Azure DevOps' `v3/`, and Assembla's `git@` URL vs
  `Git` login); the heuristic org-discovery duplicated verbatim between
  the GitHub and Hugging Face providers moved into the base class.
  `tests/test_output_golden.py` locks human/CSV/URL outputs byte-for-byte
  and `--help` output is identical to pre-refactor.

### Fixed

- Repository discovery (`git ls-remote`): the private key path is now
  shell-quoted in `GIT_SSH_COMMAND`, so key paths containing spaces or
  shell metacharacters no longer break (or hijack) the ssh command.
- Username extraction for "successfully authenticated as USER" banners
  (e.g. Azure DevOps): a specific pattern now runs before the generic
  fallback, which non-greedily captured the literal word "as".
- Azure DevOps `test_repository_access`: documents that `owner` must be
  the compound `organization/project` to form a valid
  `v3/{org}/{project}/{repo}` SSH URL (behavior unchanged, contract now
  explicit and tested; pending re-verification against Microsoft docs).
- Repository discovery via `git ls-remote` now also passes
  `UserKnownHostsFile=/dev/null`, matching the direct-ssh path — provider
  host keys are no longer persisted into the user's real `~/.ssh/known_hosts`.
- `_run_ssh_command` coerced a legitimate SSH exit code of `0` into the
  failure sentinel (`proc.returncode or -1`); exit codes are now reported
  as-is. Effects: an unrecognized banner on an exit-0 server no longer
  reports "Authentication failed - unknown error" (it reports an
  unauthenticated-but-reachable result), and the generic provider's
  exit-0 success branch — previously dead code — is now reachable.
- Exit-code precedence: a flagged key (exit 4) was overwritten when all
  servers were unreachable (2) or discovery found nothing (3); the
  key-level security finding now takes precedence, and the README
  documents the ordering.

### Removed

- Dead code paths: `ServerValidator.validate_servers` / `add_provider` /
  `get_supported_servers` (no callers), three unused `GitHubProvider`
  methods (`get_user_public_repositories`, `enhanced_organization_discovery`,
  `get_repository_insights`), the unreachable `requires_repo_path`
  branches in `utils/output.py` (no provider ever set the flag; the README
  example output was updated accordingly), and the vestigial
  `HAS_TQDM` / `HAS_AIOHTTP` optional-import guards (both packages are
  hard dependencies, so the fallback branches could never run).

### Security

## [1.7.0] - 2026-12-03

### Added

- Custom server support (issue #63): `--server [TYPE@]HOSTNAME[:PORT]`
  (repeatable, comma-separated) and `--servers-file FILE` (one target per
  line, `#` comments ignored) validate keys against self-hosted or
  otherwise unlisted SSH Git servers. TYPE picks the banner parser:
  `gitlab`, `gitea`, `github` (Enterprise, SSH-only — no github.com API
  calls) or `generic` (default, works with any SSH git server).
- `--ssh-user NAME` to set the SSH login username for custom server targets
  (default `git`), for deployments that changed the login account.
- Custom-target results appear under collision-safe display names
  (`TYPE-HOSTNAME[:PORT]`, e.g. `gitlab-git.corp.example.com:2222`) in all
  outputs including CSV and `--json`; API-based organization discovery is
  not available for custom targets (manual `--org` only).
- `--json FILE` option that writes a machine-readable JSON summary: key
  analysis (type, bits, fingerprints, comment), validation results,
  organization discovery, and repository discovery, plus the tool version.
  Use `--json -` to emit pure JSON on stdout (human-readable output is
  suppressed in that mode). Addresses issue #6.

### Fixed

- Windows (MINGW/MSYS/Cygwin) fallback in `scripts/install.sh` no longer
  installs a uv version (`0.12.23`) that the project's own
  `[tool.uv] required-version` window rejects; it now installs a compatible
  range and `scripts/README.md` states the current pinned version.

### Changed

- Clearer error messages for unusable key files (issue #8): empty files are
  rejected explicitly; corrupted OpenSSH keys are diagnosed (truncated body,
  invalid base64, unrecognized structure) instead of a single generic
  message; the fallback message now lists supported formats; and
  passphrase-protected keys analysed structurally carry an explicit note that
  server validation is not possible without the passphrase.
- Dependency bumps from open dependabot PRs (#57–#62): cryptography
  50.0.1 → 50.0.2, asyncssh 2.24.0 → 2.24.1, aiohttp 3.14.3 → 3.14.4,
  ruff 0.16.9 → 0.16.10, mypy 2.3.0 → 2.4.0, uv 0.12.23 → 0.13.4 (including
  the `[tool.uv] required-version` window and hash-pinned
  `requirements-uv.txt`).
- CI: uv cache enabled on every `setup-uv` step (issue #4; proposed in
  PR #5 by @prgyn8, whose ruff half was already adopted in 1.6.0).

### Security

- PyPI/TestPyPI publishing switched to trusted publishing (short-lived OIDC
  tokens via `pypa/gh-action-pypi-publish` with `id-token: write`), removing
  the long-lived `PYPI_API_TOKEN`/`TESTPYPI_API_TOKEN` secrets from GitHub
  Actions (issue #19). Requires one-time pending-publisher setup in PyPI and
  TestPyPI project settings; tokens can be revoked once the first
  trusted-publish succeeds.

## [1.6.0] - 2026-10-06

### Added

- Library deprecation warnings (e.g. cryptography's "SSH DSA key support is
  deprecated") are now consumed during key analysis and surfaced as ⚠️ lines
  in the output instead of leaking to stderr as raw Python warnings
  (`warnings` key in the analysis result). From PR #45 by @ai-anant.
- Encrypted PKCS#8 keys (`-----BEGIN ENCRYPTED PRIVATE KEY-----`, OpenSSL's
  `genpkey -aes*` output) are now identified as `pkcs8` instead of `unknown`.
  From PR #45 by @ai-anant.
- `--validate all` keyword that expands to every supported provider (all 19),
  instead of only the six core providers scanned by default.
- `--csv FILE` option that appends a one-line CSV summary per key: key path,
  SHA256 fingerprint, then a `provider:username` entry for each identified
  account, or a single `N` when no username is found.
- `--org ORG` option (repeatable / comma-separated) to target custom
  organization name(s) during repository discovery, merged with API-discovered
  orgs by default. Requires `--discovery`.
- `--no-org-discovery` flag to skip automatic organization discovery and test
  only the org(s) supplied with `--org`.

### Changed

- Lint tooling switched from flake8 + black to **ruff** (check + format),
  credited to @prgyn8's PR #5 (uv-cache part of that PR declined; see
  DETAILED_CHANGELOG). `ruff` is configured to mirror the previous flake8
  gate (`E,F,W` @ 88 chars, same excludes); ruff 0.16's broader default rule
  sets are deliberately not enabled yet. One-time `ruff format` pass
  normalized quote style in 20 files (no logic changes); `.flake8`,
  `[tool.black]`, and the black/flake8 dev dependencies were removed.
- `--validate` now takes a single comma-separated value (e.g. `github,gitlab`)
  instead of space-separated tokens. This lets the key file follow the flag —
  `keychecker --validate all <file>` now works in any argument order, where
  previously the flag greedily consumed the path and errored.
- Multi-provider validation (`--validate all` and comma-separated lists) now
  runs providers concurrently, bounded by `--concurrency`, instead of one at a
  time — noticeably faster when validating against many providers.
- Upgraded dependencies, superseding the open dependabot PRs #50–#55 while
  honoring the lock's 7-day `exclude-newer-span` supply-chain policy (releases
  published after 2026-09-29 were deliberately not adopted): cryptography
  49.0.0 → 50.0.1, aiohttp 3.14.2 → 3.14.3 (pulls yarl 1.25.1), tqdm 4.69.0 →
  4.70.1, types-tqdm → 4.70.0.20260906 (drops its types-requests dependency),
  and uv-managed pip 26.1.2 → 26.2.1. Minimum-version specifiers in
  `pyproject.toml` and `requirements.txt` updated to match.
- uv pinned for hashed/Windows installation and CI bumped to 0.12.23:
  refreshed `requirements-uv.txt` (new version + PyPI hashes), the stale
  fallback pin in `scripts/install.sh` (was 0.11.32), the `setup-uv` version
  in `ci.yml`/`publish.yml` (was 0.12.0), and `scripts/README.md`. Still
  inside the supported `>=0.12.0,<0.13.0` range.
- Regenerated the checked-in `sbom/` SBOMs via `scripts/ci/aidc-sbom-all.sh`
  from a clean tree so they reflect the new dependency versions.

### Deprecated

### Removed

### Fixed

- Editable/wheel build no longer fails with "Multiple top-level packages
  discovered in a flat-layout" — package discovery is now pinned to
  `keychecker*` so the `logs/` directory is not treated as a package. Also
  pointed `license` at the actual `LICENSE` file (was the nonexistent
  `LICENSE.md`) using the SPDX-string form.

### Security

- Transitive lock upgrades closing all `pip-audit` findings:
  multidict 6.7.1 → 6.9.1 (CVE-2026-104874, reference-leak memory
  exhaustion in items-view set operations; fix release 6.9.1 — 7.0.0 is
  excluded by aiohttp's own `multidict<7.0` cap) and urllib3 2.7.0 → 2.8.0
  (PYSEC-2026-4175 proxy-TLS config mixups, PYSEC-2026-4176 Deflate
  infinite loop, PYSEC-2026-4177 unbounded chunk-size buffering). Both
  fix releases predate the lock's 7-day `exclude-newer-span` cutoff, so no
  policy bypass was needed. `pip-audit` on the locked set is now clean.
- uv-managed pip upgraded 26.1.2 → 26.2.1 in `uv.lock`; 26.1.2 is affected by
  published advisory PYSEC-2026-3721 (fix: 26.2).
- `publish.yml`: workflow inputs/context (`github.event.inputs.version`,
  `github.event.release.tag_name`) are now passed to `run:` steps through
  `env:` variables instead of direct `${{ ... }}` interpolation, closing
  shell-injection vectors flagged by semgrep / fresh-eyes review.
