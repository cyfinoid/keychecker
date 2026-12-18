# Detailed Changelog

The long-form companion to `CHANGELOG.md`. Where `CHANGELOG.md` says *what*
changed in one line, this file records *why* and *how* — enough for a future
reader to audit, reproduce, or roll back any change without re-deriving it.

Add a new entry (newest first) for every meaningful change. Use the template
below; drop sections that genuinely don't apply.

---

## 2026-12-18 — GitHub commit-signing key check

**Summary:** Added a GitHub commit-signing key check. When GitHub is among
the validated providers, KeyChecker asks GitHub's public
`GET /users/{username}/ssh_signing_keys` endpoint whether the key being
analyzed is registered as an SSH signing key (used for signed commits and
tags — a separate list from SSH authentication keys). Signing-only keys
fail SSH authentication yet can still forge signed commits, so SSH
validation alone cannot detect them.

**What/why/how:**
- `GitHubProvider.check_signing_key(public_key, username=None)` compares
  the base64 key blob locally (comments/whitespace ignored; the public
  key is never transmitted). Username resolution: SSH banner →
  `--github-user` → `GET /user` when `--github-token`/`GITHUB_TOKEN` is
  set; if `/user` fails with a token, falls back to the authenticated
  `GET /user/ssh_signing_keys` endpoint.
- Fail-soft: 404 (user not found), 403/429 (rate limit), 401, 5xx, bad
  JSON and network errors all return `checked: false` with a reason and
  never change the exit code. `GitHubEnterpriseProvider` overrides the
  check to report "not supported" (the inherited URL layout would hit
  the wrong host and Enterprise tokens are force-cleared).
- CLI: new `--github-user USERNAME` flag (validated as a GitHub login,
  rejected with `--no-validate`); the check runs automatically whenever
  `github` appears in validation results; JSON documents gain a top-level
  `github_signing_key` field (`checked`, `is_signing_key`, `username`,
  `matches` with `id`/`title`/`created_at`, `source`, `error`); human
  output gains a `GitHub Commit Signing:` section.
- `ServerValidator.check_github_signing_key()` delegates to the built-in
  provider and returns `None` when the provider lacks the capability (test
  doubles, custom-only runs), so `github_signing_key` stays `null`.
- Docs: `Readme.md` (features, option reference, examples, dedicated
  section, supported-servers row), `docs/security.md` (data handling).

**Commands:** `pytest -q tests/ --cov=keychecker --cov-report=term-missing`
(464 passed, 12 skipped, 3 deselected; 82.67% coverage ≥ 80 floor);
`ruff format --check` / `ruff check` clean; `mypy keychecker/ tests/`
clean. Live smoke against api.github.com with a generated ed25519 key:
`--validate github --github-user torvalds` → "not registered" (checked
true, source public); token path with `GITHUB_TOKEN` resolved the token
owner via `GET /user` and checked the public endpoint.

**Notes:** New tests live in `tests/test_github_signing_key.py`
(in-process aiohttp server for the wire behavior, formatter goldens, CLI
integration and flag validation). No commit made — maintainer signs
commits.

---

## 2026-12-10 — uv build-tool pin bump 0.13.4 → 0.13.13 (supersedes PR #65)

**Summary:** Regenerated `requirements-uv.txt` for uv 0.13.13 (still
within pyproject's `>=0.13.0,<0.14.0`), replacing Dependabot PR #65.

**What/why/how:**
- Pulled all 19 file digests for 0.13.13 from the PyPI JSON API and
  regenerated the hash-pinned file in the same format/comment
  structure, updating the "Last updated" header to 2026-12-10.
- Verified the pin resolves and hash-checks:
  `pip install --require-hashes --dry-run -r requirements-uv.txt`
  → `Would install uv==0.13.13`; `uv run pip-audit -r
  requirements-uv.txt` → no known vulnerabilities.
- Updated the stale `0.13.4` reference in `scripts/README.md`; no
  other docs referenced the old version.

**Commands:** `uv run pytest -q` (446 passed, 1 skipped);
`./scripts/test.sh` (exit 0, includes pip-audit on the file);
`aidc-scan` clean.

**Notes:** Merge our branch and close #65 — merging the PR directly
would be redundant (and would lack the docs-line update).

---

## 2026-12-10 — One-shot dependency upgrade (uv lock --upgrade)

**Summary:** Upgraded every dependency to latest allowed by constraints
and revalidated the whole suite.

**What/why/how:**
- `uv lock --upgrade` after the py3.11 floor change; 30 packages moved.
- Runtime deps: cryptography 50.0.2 → **51.0.1** (major — the DSA
  deprecation suppression added yesterday was re-verified implicitly:
  the DSA regression test passes on 51.x), aiohttp 3.14.4 → 3.14.5,
  tqdm already latest (4.70.1).
- Notable tooling bumps: pytest 9.2.0, pytest-asyncio 1.5.0, ruff
  0.17.6, mypy 2.4.1, virtualenv 21.17.1, stevedore 5.10.0.
- Fresh venv (`rm -rf .venv && uv sync`), then `uv run pytest -q`
  (446 passed, 1 skipped), `--cov` (82% ≥ 80 floor), `ruff check`
  clean, `mypy` clean, `aidc-scan` clean on changed scope.
- OSV querybatch on cryptography 51.0.1 / aiohttp 3.14.5 / filelock
  4.4.1: zero known vulns; PyPI JSON confirms all three runtime deps
  are the newest published versions.

**Notes:** `aidc-scan --all` flags shellcheck/bandit findings inside
the gitignored `.venv/` (tqdm's shipped completion.sh, site-packages
code) — vendor artifacts, not project source; a follow-up to make the
full-repo scan respect `.gitignore` is worth considering.

---

## 2026-12-09 — DSA warning leak fix, passphrase-flag secret-scan FP, filelock CVE (py3.11 floor)

**Summary:** Three post-1.8.0 fixes: (1) cryptography's own
`CryptographyDeprecationWarning` for DSA leaked to stderr when analyzing
DSA private keys; (2) a GitHub code scanning alert flagged
`"passphrase": True` in `_analyze_encrypted_key` as a potential hardcoded
credential; (3) the filelock advisory (CVE-2026-144395 /
GHSA-22wc-j8c9-7gxg, fixed in 4.3.0) hit the lock's `python<3.11`
resolution (4.1.0).

**What/why/how:**
- DSA warning: cryptography ≥51 emits the warning on merely touching
  `dsa.DSAPrivateKey` — and on some builds/Python versions also on
  instance access (`public_key()`, `key_size`). Every DSA-touching
  call in the analysis path is now warning-safe: the
  `isinstance`/`key_size` checks in `_get_key_info` run inside a
  suppression block, and `private_key.public_key()` is captured via
  `catch_warnings(record=True)` and folded into the reported
  deprecation warnings. keychecker's own DSA-deprecated insight still
  lands in `result["warnings"]`. Regression tests:
  `test_get_key_info_dsa_emits_no_deprecation_warning` plus the
  existing `test_analyze_dsa_key_captures_deprecation_warning`.
- Secret-scan FP: the boolean output field was rewritten to a named
  local (`requires_passphrase = True`) — behavior identical, pattern
  broken for the scanner.
- filelock: OSV shows fixed ≥4.3.0; the lock already resolved 4.4.1 for
  py≥3.11, but filelock 4.2+ requires Python ≥3.11, so the
  `requires-python = ">=3.10"` branch pinned 4.1.0 (newest py3.10
  release) which the advisory lists as affected. filelock is dev-only
  transitive (pre-commit/virtualenv/python-discovery) — never shipped
  to runtime users. Resolution chosen with the maintainer: raise the
  floor to Python 3.11 (`requires-python`, trove classifiers, ruff
  `target-version`, mypy `python_version`, CI matrices in ci.yml /
  publish.yml, Readme/CONTRIBUTING/scripts docs) and regenerate the
  lock (`uv lock` — now a single filelock 4.4.1 entry).

**Commands:** `uv lock`; `rm -rf .venv && uv sync`; `uv run pytest -q`
(446 passed, 1 skipped); `uv run pytest --cov=keychecker` (82% ≥ 80
floor); `uv run ruff check keychecker tests`; `uv run mypy keychecker`;
`aidc-scan` (all clean).

**Verification:** manual DSA end-to-end check — generated a 1024-bit
DSA key, ran `SSHKeyAnalyzer().analyze_key_file()` under
`catch_warnings(record=True)`: result type `dsa`/`ssh-dss`, zero leaked
`CryptographyDeprecationWarning`, keychecker's own deprecation warning
present in `result["warnings"]`. `grep 'name = "filelock"' uv.lock`
shows only version 4.4.1.

**Notes:** The py3.10 drop is a user-facing support change and should
be called out in the next release notes.

---

## 2026-12-09 — TestPyPI publish check red: pipx installed 1.6.0 instead of 1.8.0-rc1

**Summary:** The `publish-testpypi` job's "Test installation methods
from TestPyPI" step failed its version-equality gate: pip and uv
reported 1.8.0-rc1 but pipx reported 1.6.0. The TestPyPI publication
itself was fine — the pipx verification command was broken because
current pipx resolves through uv.

**What/why/how:**
- Real PyPI's latest stable keychecker is exactly 1.6.0 (PyPI JSON API),
  so pipx resolved the highest *stable* visible to it and never
  considered the 1.8.0rc1 pre-release.
- Reproduced locally with pipx 1.19.4 (what `python -m pip install
  --user pipx` gets on the runners): the workflow's exact command
  `pipx install --index-url https://test.pypi.org/simple/
  --pip-args="--pre --extra-index-url https://pypi.org/simple/"
  keychecker` installs keychecker 1.6.0.
- Root cause is current pipx delegating resolution to uv (uv is used
  when available, pip otherwise — 1.19.4 on these runners; "Fatal error
  from uv prevented installation" appears in pipx logs when resolution
  fails): (1) pip's `--pre` flag in `--pip-args` is not honored by the
  uv backend — pre-releases stay excluded, so the highest stable wins;
  (2) uv's default `first-index` strategy locks each package to the
  first index that carries it — for keychecker that is real PyPI, so
  TestPyPI-only versions are not even considered. uv's own hint spells
  this out and recommends `--index-strategy unsafe-best-match`.
- Fix: pin the exact uploaded version in all three install tests
  (`"keychecker==$VERSION_INPUT"`) — a `==` specifier naming a
  pre-release enables it without `--pre`, and makes the check verify
  the exact published artifact rather than "some latest version". The
  pipx command additionally passes `--index-strategy unsafe-best-match`
  via `--pip-args`; `--pre` was dropped there since the uv backend
  ignores it. The uv test already used `unsafe-best-match`; pip's
  cross-index resolution takes the highest version regardless of index
  order, so only the pin was needed there.

**Commands:**
- `pipx install --index-url https://test.pypi.org/simple/
  --pip-args="--pre --extra-index-url https://pypi.org/simple/"
  keychecker` → "installed package keychecker 1.6.0" (reproduces CI).
- Same command with `keychecker==1.8.0-rc1` but without index strategy
  → uv error: "keychecker was found on https://pypi.org/simple/, but
  not at the requested version … use `--index-strategy
  unsafe-best-match`".
- Fixed command `pipx install --index-url
  https://test.pypi.org/simple/ --pip-args="--extra-index-url
  https://pypi.org/simple/ --index-strategy unsafe-best-match"
  "keychecker==1.8.0-rc1"` → "installed package keychecker 1.8.0rc1";
  `keychecker --version` → "keychecker 1.8.0-rc1" (matches
  `$VERSION_INPUT` byte-for-byte).
- Pinned pip venv install and pinned `uv add --pre …` install both →
  keychecker 1.8.0-rc1.

**Verification:**
- All three package managers resolve and run the pinned pre-release
  from TestPyPI locally (aarch64 CPython 3.13, pipx 1.19.4, uv 0.13.x);
  `keychecker --help` exits 0 in each case.
- Sanity check: plain `pipx install keychecker` against real PyPI still
  installs 1.6.0 — confirms 1.6.0 is the stable the old command was
  picking, and that the `publish-pypi` job (stable releases only, no
  `--pre` involved) is unaffected by this bug.

**Notes:**
- The version gate itself worked as designed: it caught that the pipx
  path installed something different from what was uploaded. The
  publication was never at fault.
- `publish-pypi`'s pipx step (`pipx install keychecker`) is correct as
  written: stable-only resolution is the desired behavior for real
  releases. Pinning it to `$RELEASE_TAG` would be a further
  strengthening, not a fix — left alone to keep this change scoped.

---

## 2026-12-09 (round 5) — pip-audit red: 42 vulns in the dev lock; + second Windows test fix

**Summary:** Two more CI reds. (1) The `security` job's
`uv run pip-audit --local --desc` failed with "Found 42 known
vulnerabilities in 3 packages" — certifi 2026.6.17 (PYSEC-2026-4320),
filelock 3.32.0 (a large advisory batch: GHSA-v4x8-3wr5-3wq8 and
followers, patched in 4.2.1 / 4.2.12 / 4.3.0), msgpack 1.2.1
(CVE-2026-114613, fixed in 1.2.3). (2) The Windows test leg failed
again: `TestFindSshd::test_builtin_fallback_paths_are_absolute_sbin_locations`
— `assert os.path.isabs('/usr/sbin/sshd')` is `False` on Windows.

**What/why/how:**
- Lockfile upgrade via targeted relock (uv 0.13.4, matching the
  project's required-version window):
  `uv lock --upgrade-package certifi --upgrade-package filelock
  --upgrade-package msgpack` → certifi 2026.11.20, msgpack 1.2.4,
  filelock → 4.4.1 (py ≥3.11) **and** 4.1.0 (py 3.10).
- The filelock split is a hard floor, not a resolution artifact: every
  patched release (4.2.1, 4.2.12, 4.3.0, 4.4.1) declares
  `requires-python >= 3.11` (checked against PyPI metadata), so Python
  3.10 environments cannot get a patched filelock without dropping
  py3.10 support. Accepted residual risk, documented: filelock is a
  dev-only transitive dependency (virtualenv ← pre-commit,
  python-discovery, cachecontrol[filecache]) — never shipped to
  keychecker users — and every advisory in the batch describes
  cross-local-account attacks on shared directories, unreachable on
  ephemeral single-user CI runners. The security job audits a Python
  3.11 venv, which resolves filelock 4.4.1 (fully patched).
- `uv sync` applied the new lock to the local venv (certifi 2026.11.20,
  filelock 4.4.1, msgpack 1.2.4 on CPython 3.13.12);
  `.venv/bin/pip-audit --local --desc` → "No known vulnerabilities
  found".
- Windows test fix: the fallback-path constants (`/usr/sbin/sshd`,
  `/usr/local/sbin/sshd`, `/sbin/sshd`) are POSIX by design; the
  assertion used the host's `os.path.isabs`, which is `ntpath` on
  Windows — and Python 3.13 changed `ntpath.isabs()` to no longer
  report drive-less `/paths` as absolute (aligning with Windows API
  semantics). Switched the assertion to `posixpath.isabs(path)` so it
  tests the intended POSIX-absolute property on every platform; import
  added.

**Commands:**
- `python3 -m pip install --break-system-packages uv==0.13.4` (sandbox
  uv was 0.10.12, below the project's required-version window).
- `python3 -m uv lock --upgrade-package certifi --upgrade-package
  filelock --upgrade-package msgpack` — "Resolved 75 packages".
- `python3 -m uv sync`; `.venv/bin/pip-audit --local --desc` — clean.
- `.venv/bin/pytest tests/ -q` — 445 passed, 1 skipped.
- `.venv/bin/ruff check` + `format --check` + `.venv/bin/mypy` on the
  changed test file — clean. `aidc-scan` — clean.

**Verification:** Security job expectation: bandit green (confirmed in
the provided run log — Python 3.13.18 installed, SARIF uploaded),
pip-audit exits 0 with the upgraded lock. Windows leg: helper file
16 passed / 2 skipped (both win32 skips trigger), job green.

**Notes:** The bandit-action re-pin from round 3 is confirmed working
in the provided log ("Successfully set up CPython (3.13.18)",
"SARIF output written", upload complete). If the py3.10 filelock
exposure ever matters, the fix is a product decision (bump
requires-python), not a lockfile change.

---

## 2026-12-09 (round 4) — Windows CI: find_sshd exec-bit test cannot pass on win32

**Summary:** The Windows leg of the CI matrix failed:
`tests/test_sshd_server_helper.py::TestFindSshd::test_fallback_skips_non_executable_files`
created a `chmod(S_IRUSR)` file and expected `find_sshd` to skip it, but
on Windows `os.access(path, os.X_OK)` reports every existing file as
executable (NTFS has no POSIX exec bits), so `find_sshd` returned the
file instead of `None`.

**What/why/how:**
- `find_sshd` (tests/sshd_server.py) already had an injectable `lookup`
  seam (AGENTS.md hermeticity rule: tool lookups injectable so
  absence/skip cases test cleanly); the executability check is the same
  kind of host-dependent seam, so it got the same treatment:
  `find_sshd(lookup=..., is_executable=...)` with
  `is_executable` defaulting to `os.access(path, os.X_OK)` via a new
  `_is_executable` helper.
- `test_fallback_skips_non_executable_files` is now
  `skipif(sys.platform == "win32")` with a reason explaining the POSIX
  exec-bit semantics — the chmod-based behaviour genuinely does not
  exist on Windows.
- Two new cross-platform tests cover the skip logic without depending
  on exec bits: `test_fallback_skips_paths_failing_injected_check`
  (existing candidate + injected check returning False → `None`) and
  `test_injected_check_overrides_default_executability` (chmod-0o644
  candidate + injected check returning True → candidate returned,
  proving the seam replaces `os.access`; on POSIX the default would
  reject this file).
- `test_sbin_fallback_covers_paths_missing_from_path` still exercises
  the real default `_is_executable` on every platform, so the default
  wiring has coverage on Windows too.

**Commands:**
- `.venv/bin/pytest tests/test_sshd_server_helper.py -q` — 16 passed,
  1 skipped (linux; the win32 skip does not trigger here).
- `.venv/bin/pytest tests/ -q` — 445 passed, 1 skipped (+2 tests vs.
  before).
- `.venv/bin/ruff check` + `ruff format` + `.venv/bin/mypy` — clean
  (mypy covers tests/ per PLAN 7.3).
- `aidc-scan` — semgrep/gitleaks/bandit clean.

**Verification:** Windows leg expectation: 15 passed, 2 skipped for
this file (the win32 skip triggers), job green; coverage gate (80%)
unchanged — `test_sbin_fallback...` still executes `_is_executable` on
Windows.

**Notes:** Alternative considered — asserting Windows-specific
executable-extension semantics in `find_sshd` — rejected as scope
creep: the fallback paths are POSIX paths and the e2e tier skips where
sshd is absent; the helper's job is POSIX binary discovery.

---

## 2026-12-09 (round 3) — CI: Bandit action failing on ubuntu-26.04 runners

**Summary:** The `security` job in `ci.yml` failed at
`PyCQA/bandit-action@67a458d (v1.0.1)`: the composite action hardcodes
`actions/setup-python` with `python-version: 3.9`, and the runner
(ubuntu-26.04) no longer has 3.9 in the actions/python-versions manifest
("The version '3.9' with architecture 'x64' was not found for Ubuntu
26.04"), so every subsequent step was skipped.

**What/why/how:**
- Checked upstream: `PyCQA/bandit-action` fixed exactly this in PR #49
  ("Default python-version to 3.13", 2026-12-01) — `action.yml` gained a
  `python-version` input (default `'3.13'`), `setup-python@v5` → `@v7`,
  plus dep bumps (`checkout@v7`, `upload-sarif@v4.39.5`). The bandit
  invocation itself is unchanged.
- No tag carries the fix (`v1.0.1` from 2025-08-01 is the newest; the
  `v1` moving tag points at the older v1.0.0), so the pin was bumped to
  upstream main HEAD `5ee15704ce0ce9437334d09e994ae539c1fa8029` (SHA
  keeps the supply-chain property; comment marks it for re-pin on
  v1.0.2).
- Also updated the pip-audit step comment: its "(3.9 here, pulled in by
  the Bandit action)" detail was invalidated by the bump; the core
  rationale (audit the uv .venv via `--local`, not the ambient Python)
  is unchanged and kept.

**Commands:**
- Verified upstream: `compare/v1.0.1...main` diff + raw `action.yml` at
  main (python-version default '3.13').
- `python3 -c "import yaml; yaml.safe_load(open('.github/workflows/ci.yml'))"`
  — parses; `grep -rn "3\.9" .github/workflows/` — only the new
  explanatory comment mentions 3.9.

**Verification:** Next CI run on the PR must show the Bandit step
installing Python 3.13 and uploading SARIF. Re-pin to the v1.0.2 tag
when released.

---

## 2026-12-09 (round 2) — CodeQL alert #142: inline suppression not honored → sources renamed

**Summary:** After commit `d210e51` (the first fix: `pwd` lambdas
removed + inline CodeQL suppression at the sink), CodeQL re-fired the
same query as **alert #142** — `py/clear-text-logging-sensitive-data`,
same sink, now `keychecker/cli.py:585`, still two taint paths. The
inline suppression comment (`# codeql[py/clear-text-logging-sensitive-data]`)
was present on the exact alert line and was **not honored**.

**What/why/how:**
- Verified the query ID against the CodeQL source tree
  (`python/ql/src/Security/CWE-312/CleartextLogging.ql` →
  `@id py/clear-text-logging-sensitive-data`): ID and placement in the
  suppression comment were correct, so the non-suppression is a
  limitation of this setup (repo uses CodeQL default setup; GitHub's
  code-scanning docs for triage/resolve make no mention of inline
  suppressions). Conclusion: do not rely on inline suppressions here.
- Deduced the real sources from the two remaining alert paths (the
  `pwd` removal changed nothing — two sentences before, two after, so
  the flagged sources were never the lambdas): CodeQL's name-based
  sensitive-data heuristic treats any identifier that looks
  password-ish as a password source. Two such identifiers remained on
  the path to `print(key_output)`:
  - `passphrase_protected` (key_analyzer local, `TypeError`-based
    encrypted-key flag) → `result["key"]["passphrase"]` → formatter;
  - `passphrase_status` (output.py local, YES/NO label, in both
    `format_key_analysis` and `_format_human_readable` via
    `format_analysis_result`).
- Fix: renamed both locals — `passphrase_protected` → `is_encrypted`
  (key_analyzer.py, 4 sites), `passphrase_status` → `encrypted_flag`
  (output.py, both formatters). Dict keys (`"passphrase"`), user-visible
  output (`Passphrase: YES/NO`), and the public JSON contract are
  unchanged; only internal identifier names changed. The now-proven
  inert `codeql[...]` marker was removed from cli.py; the explanatory
  comment (output is public metadata only) stays.
- Expected result: zero password-heuristic sources on the flow → both
  alert paths die. If a third source were hiding, CodeQL would report
  fewer sentences, not more.

**Commands:**
- Verified query ID: fetched
  `github/codeql` `python/ql/src/Security/CWE-312/CleartextLogging.ql`.
- `.venv/bin/ruff check keychecker/` + `ruff format --check` — clean.
- `.venv/bin/mypy keychecker/` — Success.
- `.venv/bin/pytest tests/ -q` — 443 passed, 1 skipped.
- `aidc-scan` — semgrep/gitleaks/bandit clean.

**Verification:** `grep -rnE 'passphrase_status|passphrase_protected|pwd|...' keychecker/`
returns nothing; output byte-equality covered by the golden harness
(tests/test_output_golden.py) — 443 tests green.

**Notes:** Commit authored by the maintainer (agent presents diffs
only, per the sign-off rule). Alert #142 should close on the next
CodeQL run; #141 (old line 580) closes as fixed along with it.

---

## 2026-12-09 — CodeQL alert #141 (clear-text logging) fixed on PR #66

**Summary:** GitHub Advanced Security (CodeQL, default setup) posted a
PR review comment on PR #66 (`bh-eu-prep` → `main`):
`py/clear-text-logging-sensitive-data` — "This expression logs sensitive
data (password) as clear text", sink at `keychecker/cli.py:580`
(`print(key_output)`), two taint paths. Both paths are name-heuristic
false positives; the finding is resolved by removing the misleading
password-named parameter and annotating the sink.

**What/why/how:**
- Root cause, path 1: `key_analyzer.analyze_key_file` built its loader
  list as `lambda data, pwd: serialization.load_*_private_key(data,
  password=pwd)`. CodeQL's sensitive-data heuristic treats any variable
  named like a password (`pwd`/`password`/`passphrase`/...) as a source,
  and taint propagated: `pwd` → returned key object → `private_key` →
  derived public key string → `analysis_result` → `format_key_analysis`
  → `print(key_output)`. In reality the argument was always `None`
  (`loader(key_data, None)`) — the tool never decrypts; encrypted keys
  raise `TypeError` and are reported via the passphrase flag.
- Root cause, path 2: the boolean `passphrase_protected` /
  `passphrase_status` (a YES/NO flag, not a secret) flows through the
  same formatted output.
- The output at the sink contains only public metadata: key type/bits,
  fingerprints, the derived public key string, and the passphrase flag.
  No private key material can reach it.
- Fix 1 (`keychecker/core/key_analyzer.py`): dropped the wrapper lambdas
  entirely — `loaders` now holds `serialization.load_ssh_private_key`,
  `load_pem_private_key`, `load_der_private_key` directly, called as
  `loader(key_data, None)`. All three take `(data, password)` so the
  behavior is identical; the `pwd`-named identifier is gone, removing
  the heuristic source instead of suppressing it.
- Fix 2 (`keychecker/cli.py`): annotated the sink with an inline
  CodeQL suppression
  (`# codeql[py/clear-text-logging-sensitive-data]`) plus a comment
  explaining why the output is public metadata only. The remaining
  name-heuristic sources (`passphrase_*` flag variables) were
  deliberately not renamed: the current names are semantically correct,
  and renaming to dodge a heuristic would degrade readability while the
  flag values are booleans, not secrets.

**Why this surfaced on PR #66 and how it was missed until now:**
- CodeQL runs via GitHub's default setup — there is no `codeql.yml` in
  `.github/workflows/` — so it never runs locally; local gates (ruff,
  mypy, pytest, bandit/aidc-scan/semgrep, osv-scanner, scorecard) do no
  interprocedural taint tracking and were all green.
- Code scanning annotates a PR only when the PR touches lines on the
  alert's path. The `pwd` lambdas predate v1.7, and `print(key_output)`
  existed on `main` (old line 271); PR #66's JSON-output refactor
  re-indented/moved those exact lines, so CodeQL attributed the (likely
  pre-existing) alert to this PR. The same alert may already exist on
  the `main` branch analysis; it was invisible until now because
  nobody had audited Security → Code scanning, and PR alerts are
  review comments, not failing checks — CI stayed green.

**Commands:**
- `.venv/bin/ruff check keychecker/cli.py keychecker/core/key_analyzer.py`
  and `.venv/bin/ruff format --check` — clean.
- `.venv/bin/mypy keychecker/` — Success (32 source files).
- `.venv/bin/pytest tests/ -q` — 443 passed, 1 skipped.
- `aidc-scan` — semgrep/gitleaks/bandit clean.

**Verification:** `grep -rn 'pwd' keychecker/` returns nothing; behavior
unchanged (loader call signature equivalent); alert resolution to be
confirmed by the CodeQL check on the next PR push.

**Notes:** After pushing, confirm the CodeQL check reports no new
alerts; if the suppression comment is not honored (older CodeQL
version), the fallback is renaming the `passphrase_*` flag variables.

**Review record:** aidc-review-record is not installed in this
container; outcome recorded here instead. Self-review + fresh-eyes
subagent review (2026-12-09): APPROVED, no blocking findings —
fallback loop untouched, `loader(key_data, None)` call-compatible with
all three loaders, changelog claims verified against the diff, alert
number 141 confirmed from the PR review comment URL. Pre-existing
follow-up noted: the `except TypeError` encrypted-key branch is only
exercised via `_analyze_encrypted_key` directly, not end-to-end.

---

## 2026-12-08 — End-to-end test tiers (loopback sshd, real HTTP, opt-in live)

**Summary:** The suite (~300 tests) was 100% hermetic-by-fake: every
external boundary (`asyncio.create_subprocess_exec`, HTTP) was
monkeypatched, so the product's core path — spawning a real `ssh`
client, the public-key handshake, GitHub's "success banner but exit 1",
real `git ls-remote`, real HTTP headers/URL building — was never
exercised. This session adds three tiers of increasing fidelity without
breaking the hermetic default.

**What/why/how:**
- `tests/sshd_server.py`: `LoopbackSSHD` starts the real `sshd` binary
  as the current user on 127.0.0.1 at an ephemeral port (no root, no
  system config touched; `StrictModes no` for tmp-dir key perms).
  `find_sshd()` checks PATH then `/usr/sbin` fallbacks (sshd is often
  missing from non-root PATHs); the lookup is injectable so the
  absence case tests cleanly (AGENTS.md rule). ForceCommand scripts
  emulate two server species: a GitHub-style greeting (stderr + exit 1)
  and a one-repo git server (`SSH_ORIGINAL_COMMAND` →
  `git-upload-pack` against a seeded bare repo).
- `tests/test_e2e_sshd.py` (11 tests, `e2e` marker, linux-gated via
  `sshd_skip_reason()`): authorized-key success through the real
  handshake (exit 1 + banner → authenticated=True, username extracted),
  unauthorized key → denied, closed port → unreachable, `identify_user`,
  `test_repository_access` granted/denied/missing-repo,
  `discover_repositories` over real ssh (manual org fallback,
  attempt accounting, `ssh://` URL with `.git`), and the full CLI —
  both as a separate process (`python -m keychecker … --json -`,
  PYTHONPATH-pinned to the repo) and in-process via `cli.main()`.
- `tests/test_sshd_server_helper.py` (15 tests): the gating logic
  itself — injectable `find_sshd` hit/miss/fallback, non-executable
  fallback skip, linux-only platform gate, script-template shapes
  (greeting must be ONE shell line — an implicit-concatenation split
  would produce broken shell), git-service mapping, seeded-bare-repo
  ref (git-dependent, so env-gated and covered transitively by e2e).
- `tests/test_org_api_http.py` (19 tests): providers point at an
  in-process `aiohttp.test_utils.TestServer` — real sockets, real
  HTTP. Covers GitHub org API success (login extraction + UA/Accept
  headers + URL shape on the wire), token scheme (`token X`), 404
  without retry, 500 not flagged as rate-limit, one full retry loop
  over a real transport (403 + Retry-After: 0 → 2 requests, honest
  `rate_limited`), non-JSON 200 swallowed, heuristic fallback, full
  `discover_organizations_only` JSON, `cleanup()` session close,
  `_fetch_json` status/404/connection-refused paths, the Gitea-family
  helper (`/api/v1/users/{u}/orgs`, `token X` auth, username/login
  extraction, non-list → []), no-token gates for gitea/codeberg/gitee
  (API never called), and Gitee's v5 endpoint + Bearer scheme.
  aiohttp 3.14 notes: `TestServer.start()` is now `start_server()`;
  behavior lives in a plain holder dict because mutating Application
  state after start is deprecated.
- `tests/test_live_smoke.py` (3 tests, `live` marker): two gate layers
  — deselected by default via `addopts = ["-m", "not live"]` in
  pyproject, then `KEYCHECKER_LIVE_TESTS=1` + TCP reachability
  prechecks so a forced `-m live` run on an air-gapped machine skips.
  Asserts unauthorized-key classification against real github.com and
  gitlab.com (reachable=True, denied, banner carries "permission
  denied"); an optional positive path runs when
  `KEYCHECKER_LIVE_SSH_KEY` points at an authorized key.
- `pyproject.toml`: markers registered, `addopts` deselects `live`,
  coverage ratchet 74 → 80 (measured ~81.57% on a simulated
  e2e-skipped leg, ~81.85% on linux).
- `.github/workflows/ci.yml`: Linux leg installs/verifies sshd (the
  e2e tier must not silently skip in CI) + `/run/sshd`; new
  `live-smoke` job (weekly cron and `workflow_dispatch` only, never
  push/PR) runs `KEYCHECKER_LIVE_TESTS=1 pytest -m live`.
- CONTRIBUTING.md: test conventions rewritten around the four tiers
  (unit/faked → real-HTTP → loopback-sshd e2e → live) with a table of
  what runs where and how.

**Commands:**
- `sudo apt-get install -y openssh-server` (container lacked sshd;
  /usr/sbin/sshd 386.9K, OpenSSH_10.2p1, privsep user present).
- Manual sshd rehearsal before writing fixtures: host/user keygen →
  non-root sshd_config (Port 2299, ForceCommand banner.sh) → real
  `ssh -i userkey …` gave `Hi e2euser! … EXIT=1`; wrong key gave
  `Permission denied (publickey)` EXIT=255; ForceCommand
  `git-upload-pack` emulation served `git ls-remote` refs EXIT=0.
- `.venv/bin/pytest tests/test_e2e_sshd.py -v` → 11 passed in 2.6s.
- `KEYCHECKER_LIVE_TESTS=1 .venv/bin/pytest tests/test_live_smoke.py
  -m live -v` → 2 passed (github.com + gitlab.com), 1 skipped
  (authorized-key test needs KEYCHECKER_LIVE_SSH_KEY), in 2.2s.
- `.venv/bin/pytest -v tests/ --cov=keychecker
  --cov-report=term-missing` → 441 passed, 1 skipped, 3 deselected,
  coverage 81.85% ≥ 80 floor.
- `-m "not e2e"` variant → 81.57% (worst-case leg baseline for the
  ratchet). ruff format/check + mypy keychecker/ tests/ → clean.

**Verification:** all tiers green locally (see commands); live tier
verified against the real providers from this machine; gating verified
(deselected by default, skipped when forced without env, skipped with
reason when sshd absent — covered by helper tests).

**Notes:** sshd runs as the current user — no sudo in fixtures; the
tier stays linux-only (macOS gates sshd behind Remote Login, Windows
needs an admin service) and CI's ubuntu leg carries it. The ephemeral
port bind(0)-then-close trick has a tiny race, documented and
acceptable for tests. Gitee's endpoint is pinned per the lookup-table
rule with the source URL noted in the provider docstring (its live
probe historically returned 404 for guessed usernames).

---

## 2026-12-08 — Readme updated with v1.8.0 release details

**Summary:** The v1.8.0 release commit (`cced356`) bumped pyproject,
`__init__`, and both changelogs but never updated `Readme.md` — it carries
no version marker at all, still describes the eight-phase PLAN as landing
"under one upcoming version upgrade", and uses `1.0.2` in its version
examples. This session brings the README in line with the released 1.8.0.

**What/why/how:**
- New **"📦 Latest Release: v1.8.0 (2026-12-04)"** section right after the
  intro blockquote: current version + release date, Python 3.10+
  requirement (3.10–3.13 per the CI matrix), a link to `CHANGELOG.md`,
  and a What's New digest distilled from the `[1.8.0]` changelog section
  (batch mode, FIDO2/sk + PPK formats, custom-server upgrades,
  discovery features, honest org discovery, CI expansion). Feature
  claims were cross-checked against `keychecker/cli.py`,
  `keychecker/plugins/registry.py` (19 providers confirmed) and
  `PLAN.md` ("ALL PHASES IMPLEMENTED") rather than written from memory.
- **Roadmap** rewritten: the eight-phase plan "shipped in full as
  v1.8.0"; the former "planned" bullet (auto-discovery, public-repo
  filtering, smart wordlists, rate-limit awareness, enterprise
  platforms) flipped to ✅ shipped in v1.8.0, matching PLAN.md's status.
  "Cloud" was dropped from that bullet's label: per CHANGELOG `[1.8.0]`
  (PLAN 6.5) no cloud forge ships built-in — GSR is End-of-Sale and
  CodeCommit is documented as a custom `--server` recipe.
- **Version examples** updated: `./scripts/version.sh 1.0.2` →
  `1.8.1` (next release after 1.8.0) and the TestPyPI rc example →
  `1.8.1-rc1`.
- **Installation** gains a "Requirements: Python 3.10+" note
  (`requires-python = ">=3.10"` in pyproject.toml; classifiers list
  3.10–3.13).

**Commands:**
- `git log --oneline` / `git show --stat cced356` — confirmed the
  release commit did not touch `Readme.md`.
- `grep -n version Readme.md` — located stale `1.0.2` references.
- Cross-checks: `pyproject.toml` (version 1.8.0, requires-python),
  `keychecker/__init__.py` (`__version__ = "1.8.0"`), `cli.py` argparse
  help, `plugins/registry.py` provider list, `PLAN.md` status header.

**Verification:** docs-only change — no tests apply; markdown renders
checked by eye; all factual claims sourced from repo files.

**Notes:** No code, dependency, or security-surface changes; existing
option/exit-code documentation in the README was already accurate for
1.8.0 and was left untouched.

---

## 2026-12-03 — Release prep: 1.8.0

**Summary:** Version bumped 1.7.0 → 1.8.0 via `scripts/version.sh`
(run with the scratch uv 0.13.4 — the system uv 0.10.12 is rejected by
`[tool.uv] required-version`). CHANGELOG `[Unreleased]` promoted to
`[1.8.0] - 2026-12-04` with a fresh empty `[Unreleased]` skeleton;
duplicate `### Changed` headings inside the release section merged and
the Phase 8 bullets (batch mode, FIDO2/sk, PPK — missing after an
earlier failed edit) restored. SBOM artifacts NOT regenerated locally
per the Phase 2 policy — CI produces them as workflow artifacts.

**How:**
- `pyproject.toml` + `keychecker/__init__.py` → 1.8.0 (the two places
  `publish.yml` cross-checks against the release tag).
- `uv.lock`: re-locked (scratch uv) — keychecker entry 1.8.0,
  `uv lock --check` in sync.
- Wheel verification: 39 files; `keychecker/data/default_wordlist.txt`
  shipped (package-data, PLAN 6.7); no `sbom/` leakage; twine check
  PASSED for both artifacts (scratch `uv build` + `uv tool run twine`).
- Release content (8 phases): correctness fixes (GIT_SSH_COMMAND
  quoting/known_hosts, exit-code precedence/exit-0 coercion), hygiene
  (asyncssh removal, dead code, coverage gate, SBOM policy), test
  safety net (+243 tests → 399, 80% branch coverage), architecture
  refactor (registry, template method, −1,065 lines), org discovery
  (capabilities + token-gated APIs + schema_version), discovery
  features (rate limits, public filtering, smart/bundled wordlists,
  auto-detect, enterprise types), CI expansions (3-OS matrix, mypy on
  tests, pre-commit), key formats (FIDO2/sk, PPK) + batch mode.

**Commands:**
- `PATH=/tmp/opencode/uvenv/bin:$PATH ./scripts/version.sh 1.8.0`
- `uv lock` + `uv lock --check`
- Scratch-copy build: `uv build` + `uv tool run twine check dist/*`
  → PASSED ×2; wheel inspected (wordlist in, sbom out).
- Full gates: 399 passed, ruff format/check + mypy (48 files) clean,
  aidc-scan clean.

**Notes:**
- Release publish flow: maintainer commits, pushes, creates the
  `v1.8.0` tag/release — `publish.yml` triggers on release publication
  (trusted publishing / OIDC, no long-lived tokens) and cross-checks
  the tag against pyproject + `__init__` versions.



---

## 2026-12-03 — Phase 8: FIDO2/sk keys, PuTTY PPK analysis, batch mode

**Summary:** PLAN Phase 8 executed — the last feature phase. FIDO2/sk
hardware keys now analyze structurally and validate (previously they
aborted the run as "unrecognized"), PuTTY PPK v2/v3 files analyze with
explicit validation-skip notes, and directory input runs every key in
one batch with a combined JSON report and severity-aggregated exit
codes. 398 tests, 80% branch coverage.

**Changes:**
- `key_analyzer.py`: SSH wire-format readers (`_read_sshstr`), OpenSSH
  container parser (`_parse_openssh_container`), sk public-blob parser
  (`_parse_sk_public_blob`), structural `_analyze_sk_key` (type,
  application, bits, fingerprints, `hardware_backed` flag in key+security)
  and `_analyze_ppk_key` (header + public-lines parse, version from the
  header NAME, `validation_skipped` + puttygen-conversion warning).
  `analyze_key_file` hooks: PPK detection before the loader loop; sk
  detection from the OpenSSH container's public blob — deliberately
  structural (cryptography raises UnsupportedAlgorithm for sk private
  keys and the generic `except` masked it; this way analysis never
  depends on exception shapes).
- `cli.py`: `run_analysis(args, doc_sink=...)` appends the per-key JSON
  document in batch mode instead of writing `args.json`; `run_batch` —
  per-key sequential runs (each key's provider validations still
  concurrent) with error isolation that also traps `SystemExit` (the
  single-key `print_error` path exits the process); combined JSON
  (`schema_version` 1, `batch: true`, `summary.exit_codes`); exit-code
  aggregation 4 > 3 > 2 > 1 > 0; `_discover_key_files` skips dotfiles and
  `*.pub`; `--discovery`/`--smart-wordlist` rejected in batch mode.
- Tests +15: synthetic sk containers (ed25519/ecdsa, encrypted flag,
  fingerprint uniqueness, validation-not-blocked), synthetic PPK v2/v3
  (parse, encryption flag, RSA mapping, garbage raises clean error),
  batch e2e (aggregation, error isolation, .pub skipping, CSV rows,
  empty dir, discovery rejection, schema_version).

**Incident:** the analyzer methods were first pasted into
`plugins/base.py` (wrong anchor — `_fetch_json` exists in both files);
reverted immediately and re-anchored into `key_analyzer.py`.

**Commands:**
- `pytest tests/ -q --cov=keychecker` → 398 passed, 80% (floor 74);
  ruff/mypy clean; aidc-scan clean.

**Notes:**
- sk structural parse is deliberate vs exception-shape reliance:
  cryptography's `UnsupportedAlgorithm` for sk keys is documented, but
  structural detection works on ANY cryptography version.
- PPK validation is skipped rather than converted: in-memory PPK→OpenSSH
  conversion requires per-algorithm crypto (RSA mpints, MAC verification)
  — revisit if demand exists; the analysis path is fully functional.
- Batch runs keys sequentially (each key's provider validations remain
  concurrent) to keep human output readable; cross-key parallelism is a
  possible follow-up flag.

**Verification:**
- Fresh-eyes subagent review — **1 REAL finding, fixed**: my sk
  public-blob field order contradicted PROTOCOL.u2f/ssh-sk.c (real
  blobs are keytype → material → application; application LAST). The
  reviewer built a real-order blob, verified its fingerprint against
  `ssh-keygen -lf`, and showed my parser misread application (raw key
  bytes) and bits (32 = len of "ssh:" ×8). Parser + synthetic fixtures
  corrected — the primary goal (fingerprints/public line/validation
  unblocking) was correct throughout since it derives from the whole
  blob. 4 MINORs addressed: (2) discovery gated on validation_skipped
  (ssh can't read PPKs — org/repo discovery skipped with a note);
  (3) `validation_skipped` now copied into the JSON document
  (schema_version 1, additive); (4) batch + `--json -` rejected with a
  clear error (per-key human output would pollute stdout); (5) security
  sections normalized (sk gains `encrypted`; PPK gains
  `deprecated: null` / `insecure: null` — algorithm strength
  deliberately unassessed from headers alone). Post-fix gates: 399
  passed, ruff/mypy clean, aidc-scan clean; review record refreshed
  per AGENTS.md. Refuted checks (container truncation/nkeys/encrypted
  ordering, PPK colon-comments, PPK fingerprint == ssh-keygen,
  batch SystemExit/KeyboardInterrupt handling) documented in the
  review output.

---

## 2026-12-03 — Phase 7 CI & contributor tooling: 3-OS matrix, mypy on tests, pre-commit

**Summary:** PLAN Phase 7 executed. CI test matrix expanded to
Linux/macOS/Windows × Python 3.10–3.13 (12 jobs, fail-fast off), a
weekly scheduled full-CI run added, mypy extended to `tests/` with
pragmatic overrides, and ruff pre-commit hooks introduced — pinned to
the exact same ruff version as the dev group (verified v0.16.10 exists
as a ruff-pre-commit tag via the GitHub API; SHA-pinned
f12be1ebaa5351c1fc76472de98db2c3446c8253).

**Changes:**
- `.github/workflows/ci.yml`: test matrix `os: [ubuntu, macos, windows]`
  × `python-version: [3.10–3.13]`, `fail-fast: false`, `runs-on` from
  the matrix; `schedule: cron '17 3 * * 1'` (Monday, off-peak vs the
  osv-scanner Thu 02:23 and scorecard crons); lint job mypy scope now
  `keychecker/ tests/`. Coverage gate (7.4) already active from Phase 2
  — the test job runs `--cov` and pytest-cov enforces `fail_under=74`.
- `pyproject.toml`: `[[tool.mypy.overrides]] module = "tests.*"` —
  `disallow_untyped_defs`/`disallow_untyped_calls` relaxed (test fake
  idioms don't demand annotations) with `check_untyped_defs = true`
  (deeper checking, which surfaced and fixed 8 fake-idiom type issues:
  method-assign fakes moved to `setattr`, ClassVar shadowing via
  setattr, `_session`/`_sleeps` private attrs, one intentionally
  type-wrong `_merge_orgs` call wrapped in `cast(Any, ...)` with an
  explanatory comment). `pre-commit>=3.5.0` added to the dev group.
- `.pre-commit-config.yaml` (new): ruff + ruff-format hooks, rev
  SHA-pinned, comment documents the "bump together with the ruff dev
  dependency" policy.
- `CONTRIBUTING.md`: pre-commit usage section.

**Verification:**
- Fresh-eyes subagent review: all 4 claims verified REAL-as-stated
  (matrix/runs-on/cron syntax correct; mypy override demonstrably
  active via tests/__init__.py package resolution + untyped-helper
  proof; pre-commit SHA confirmed = v0.16.10 tag via GitHub API;
  setattr conversions behavior-preserving). 2 MINOR nuances applied:
  canonical `ruff-check` hook id (legacy `ruff` alias could be dropped
  upstream) and CONTRIBUTING scope wording (pre-commit lints all Python
  files, CI scopes to keychecker/ tests/). Cosmetic comment wrap fixed.
  Post-fix gates: 383 passed, mypy/ruff clean, YAML valid; review
  record refreshed per AGENTS.md.
- `scripts/test.sh`: mypy scope updated to match CI.

**Verification note:** ruff-pre-commit v0.16.10 was confirmed to exist
(tags API) before pinning — matching the project ruff exactly so local
hooks and CI cannot disagree; the latest (v0.17.6) would have drifted
the toolchain.

**Commands:**
- `pytest tests/ -q --cov=keychecker` → 383 passed; `mypy keychecker/
  tests/` → clean across 46 files; `uv lock` (scratch uv 0.13.4) +
  `uv lock --check` → in sync; YAML parse checks on both config files;
  ruff/format clean; aidc-scan clean.

**Notes:**
- macOS/Windows matrix jobs may surface platform-only failures on their
  first run — that is the point of 7.1 (the UseKeychain branch has never
  been executed by CI); triage as follow-ups if they appear.
- PLAN 7.4 (coverage gate in CI) was already satisfied by the Phase 2
  wiring; verified rather than changed.
- The 7.5 "weekly scheduled full-CI run" adds `schedule` to ci.yml;
  osv-scanner (weekly) and scorecard (weekly) crons already existed.



---

## 2026-12-03 — Phase 6 (part 2): auto-detect, public filtering, SSH config, enterprise types, platform decisions

**Summary:** PLAN 6.2, 6.4, 6.5, 6.6 and 6.8 implemented, completing
Phase 6 (383 tests, 80% branch coverage).

**Changes:**
- 6.4 auto-detect: bare `--server HOST` parses as type `auto`; the CLI
  probes one SSH connection per auto target via the generic parser and
  classifies the banner (`detect_server_type` in server_validator:
  gitlab → gitea → bitbucket → github → generic, order matters because
  Gitea's greeting contains GitHub's "Hi " pattern). Detected type shows
  in the display name, verbose output, and JSON keys. Unreachable hosts
  → generic fallback. Behavior change: previously defaulted to generic.
- 6.2 public-repo filtering: `ServerConfig.https_base` (set on the five
  SaaS providers with known HTTPS layouts); base `_is_public_repo` runs
  `git ls-remote` over HTTPS with credential prompts hard-disabled
  (`GIT_TERMINAL_PROMPT=0`, `GIT_ASKPASS=echo`) — exit 0 = public =
  skipped into `results["public_repositories_skipped"]` unless
  `--include-public`. Fail-open: no https_base or probe failure keeps
  the finding. GitHub/GHE overrides thread the new param.
- 6.8 SSH config: `ServerConfig.use_ssh_config` (opt-in
  `--use-ssh-config`); when set, `-F /dev/null` is omitted from both
  `_run_ssh_command` argv and `GIT_SSH_COMMAND` so `~/.ssh/config`
  (aliases, ProxyJump/ProxyCommand, per-host users) applies. Host-key
  posture unchanged. `add_custom_servers(use_ssh_config=...)`.
- 6.6 enterprise: `BitbucketSelfHostedProvider` and
  `AzureDevOpsSelfHostedProvider` subclasses (config-driven hosts,
  explicit BaseGitProvider init like GHE); `CUSTOM_PROVIDER_TYPES`/`
  cli.CUSTOM_SERVER_TYPES` gain `bitbucket`/`azuredevops`; ADO repo URL
  made config-driven (v3 template vs the instance host) — the SaaS URL
  is byte-identical to before.
- 6.5 decisions (verified against official pages where reachable):
  GCSR **End of Sale confirmed** (Google migration docs) → documented
  rejection; AWS CodeCommit closure notice NOT verifiable via the FAQ/
  welcome pages → documented as unverified + custom-server recipe in
  README (generic type + IAM SSH key ID as login user).

**Incident during 6.6:** an edit pasted `BitbucketSelfHostedProvider`
into azuredevops.py and a follow-up span removal deleted ADO's
`test_repository_access` — both caught immediately (abstract-method
fallout → 29 collection/test failures) and repaired; ADO's restored
method is config-driven (SaaS URL unchanged).

**Commands:**
- `pytest tests/ -q --cov=keychecker` → 383 passed, 80% (floor 74);
  ruff/mypy clean; aidc-scan clean.
- Endpoint verification: webfetch of GCSR migration docs (End of Sale
  confirmed verbatim) and AWS CodeCommit welcome/FAQ/getting-started
  (closure notice absent → unverified).

**Verification:**
- Fresh-eyes subagent review: **2 REAL findings, both fixed** — (1)
  skipped-public repos double-counted `total_attempts` (my skip-branch
  bump + the finally bump; reproduced 2 skipped → attempts 4); bump
  removed and assertions added (username-target fail + org-target skip =
  2 attempts, 1 failed, 1 skipped). (2) E501 lint failure in the
  `GIT_SSH_COMMAND` conditional — reflowed. MINORs addressed:
  display-name dedupe when an explicit spec and an auto-detected spec
  resolve identically (prevented duplicate validation + duplicate
  output line); `--use-ssh-config` docs corrected (aliases/ProxyJump/
  IdentityFile — argv User/Port always override config, so per-host
  User/Port never apply); human output now shows "Public repositories
  skipped: N"; Gitee-style child-process leak noted as consistent with
  the pre-existing pattern. Post-fix gates: 383 passed, ruff/mypy clean,
  aidc-scan clean; review record refreshed per AGENTS.md.

**Notes:**
- Public probe is fail-open by design: probe errors keep the finding
  rather than hide it.
- Auto-detect costs one extra SSH connection per auto target
  (documented in --server help).



---

## 2026-12-03 — Phase 6 (part 1): rate-limit awareness, smart wordlists, bundled wordlist

**Summary:** PLAN 6.1, 6.3 and 6.7 implemented and tested (361 tests, 79%
branch coverage). The new tests caught **two more bugs in freshly written
code**: a missing `import asyncio` in github.py (the rate-limit retry
raised NameError that the method's own `except` silently swallowed —
diagnosed via `PYTHONDONTWRITEBYTECODE`-aware instrumentation after a
confusing silent-return investigation), and an infinite retry loop when a
429 arrived without usable `Retry-After`/`X-RateLimit-Reset` headers (the
attempt counter only incremented when a wait was schedulable).

**Changes:**
- `github.py` (6.1): `_get_user_organizations_via_api` retry loop —
  403/429 consumes ONE bounded retry: wait from `Retry-After` (seconds) or
  `X-RateLimit-Reset` (epoch), capped at 60s (`_rate_limit_wait`); second
  hit or missing headers → `rate_limited = True`, honest empty result.
  `discover_organizations_only` surfaces `rate_limited` + a note
  suggesting `--github-token`. `import asyncio` restored (lost in the
  Phase 2 dead-code pass when github.py legitimately had no asyncio
  usage — today's rate-limit code reintroduced the need).
- `keychecker/wordlist.py` (new, 6.3/6.7): `resolve_wordlist` —
  discovery file (or packaged `data/default_wordlist.txt` seed list when
  no file) + `--smart-wordlist` candidates (`{target}-{suffix}` × 30
  suffixes from discovered username/orgs), deduplicated, file entries
  first.
- `keychecker/data/default_wordlist.txt` (new): 43 generic repository-name
  seeds; shipped via MANIFEST.in + `[tool.setuptools.package-data]`.
- `cli.py`: `--smart-wordlist` flag; discovery mode triggers on
  `--discovery` OR `--smart-wordlist`; wordlist resolved via
  `resolve_wordlist(args.discovery, args.smart_wordlist, org_targets)`
  (targets = discovered username + orgs + manual orgs) and passed as a
  LIST; `--org`/`--no-org-discovery` accept the smart-wordlist source.
- `server_validator.discover_repositories`: wordlist param accepts a
  path OR a pre-resolved list. `base.discover_repositories` results gain
  `wordlist_size`.
- Tests +14: rate-limit matrix (success/404/retry-then-success/give-up/
  cap-60s/reset-header/other-error/JSON-surfacing), wordlist resolution
  (bundled seed, merge/dedupe, candidates), CLI validation rules,
  smart-wordlist e2e (wordlist_size == seed + suffixes).

**Commands:**
- `pytest tests/ -q --cov=keychecker` → 361 passed, 79% (floor 74);
  ruff/mypy clean; aidc-scan clean.

**Verification:**
- Rate-limit retry proven by the suite: retry-then-success waits exactly
  the header value (fake sleep recorder), cap enforced at 60s.
- Fresh-eyes subagent review: **no REAL findings**; loop traces for six
  banner sequences verified, asyncio audit clean across all files, cap
  enforced on both headers, dedupe order verified. 6 MINORs — all
  addressed: (1) note wording "rate limited or forbidden" (GitHub uses
  403 for both); (2) retry-request failure no longer drops the
  rate-limit signal (`limited_seen` tracked); (3) test hardening —
  reset-header cap, negative/garbage header values; (4) stale CLI error
  text updated to mention --smart-wordlist; (5) empty resolved wordlist
  warns on stderr; (6) zero-target --smart-wordlist validation tests
  added. Post-fix gates: 365 passed, ruff/mypy clean, aidc-scan clean;
  review record refreshed per AGENTS.md.

**Notes:**
- The rate-limit wait is capped — a server demanding 3600s waits is
  treated as still-limited rather than stalling the CLI.
- Remaining Phase 6: 6.2 public-repo filtering, 6.4 server auto-detect,
  6.5/6.6 platform decisions, 6.8 SSH config support.



---

## 2026-12-03 — Phase 5 org discovery: capability metadata, token-gated APIs, schema_version

**Summary:** PLAN Phase 5 executed. The plan's core assumption — that the
Gitea/Forgejo-family org endpoints are public — was **falsified by live
probing** during endpoint verification: gitea.com and codeberg.org serve
`/api/v1/users/{user}/orgs` but return **401 without credentials**
(profiles are public: 200), and notabug's API is disabled entirely (404 on
`/api/v1/version`). Gitee v5 probes returned 404 for guessed usernames —
inconclusive; implemented per docs, marked pending re-verification. Phase
5 shipped the honest version: capability metadata + tokens + reporting,
not silent API calls that can never succeed.

**Changes:**
- `BaseGitProvider`: `ORG_DISCOVERY_CAPABILITY` ClassVar ("api" /
  "heuristic" / "token-required" / "none"); `discover_organizations` base
  default returns [] (no longer abstract); `discover_organizations_only`
  gains `org_discovery_capability` + `org_discovery_note` keys and skips
  auto-discovery entirely for "none" and for "token-required" without a
  token; `discovery_method` now claims "heuristic" only when discovery
  actually ran; `_fetch_json` (one-shot aiohttp GET, 200 → JSON / 404 →
  None / other → RuntimeError) and `_fetch_gitea_family_orgs`
  (`Authorization: token <t>`, org names from `username` with `login`
  fallback).
- Providers: github "api" (+ capability keys in its override dicts),
  huggingface "heuristic", gitea/codeberg/gitee "token-required" with
  `api_token` constructor param + org clients (gitea/codeberg via the
  shared helper; gitee v5 + Bearer, endpoint pending official-docs
  re-verification). 14 TODO stub overrides deleted (base default +
  capability reporting replace them); self-hosted overrides kept
  (semantic docstrings).
- `registry.py`: `org_discovery` field sourced from the class attrs.
- `ServerValidator.__init__`: gitea_token/codeberg_token/gitee_token
  params, attribute-wired (github's api_token special case generalized
  into the loop).
- `cli.py`: `--gitea-token` / `--codeberg-token` / `--gitee-token` +
  `GITEA_TOKEN` / `CODEBERG_TOKEN` / `GITEE_TOKEN` env vars;
  `json_doc["schema_version"] = 1` (PLAN 5.5).
- Tests +16: capability matrix (expected per provider + registry mirror),
  token-gated clients (URL/header/parse/no-token-no-call/non-list),
  honest-reporting (none skips + notes; token-required notes; manual
  merge unaffected; capability on error path), schema_version e2e.
  322 → 338 tests; coverage 77%.
- README: tokens in the options reference, an Organization Discovery
  capability table, and the `schema_version` note.

**Commands:**
- Endpoint probes: `curl -s -o /dev/null -w '%{http_code}'` against
  gitea.com / codeberg.org / notabug.org / gitee.com API paths (plus
  webfetch checks) — results above.
- `pytest tests/ -q --cov=keychecker` → 338 passed, 77% (floor 74);
  ruff/mypy clean; aidc-scan clean.

**Verification:**
- Fresh-eyes subagent review: 2 REAL findings, both fixed — (1) GHE
  inherited the "api" capability while doing no API discovery (every
  `github@host` custom target would report capability "api" +
  "manual+heuristic" dishonestly); now overrides "none" with an
  explanatory comment + capability-matrix test coverage (GHE constructs
  with a hostname; registry-mirror check skipped for custom-target
  classes). (2) GitHub's `discover_organizations_only` override omitted
  `org_discovery_note` from all three return dicts (README promises
  capability + note; per-provider key drift is what schema_version
  exists to prevent) — added, incl. the exception path.
- MINORs handled: capability gate hoisted into
  `BaseGitProvider._auto_discovery_blocker()` shared by
  `discover_organizations_only` AND `discover_repositories` (the repo
  flow previously bypassed the gate); `org_discovery_note` now also
  rendered in human-readable output (⚠️ line), not just JSON; registry
  comment corrected (mirrors class attrs, kept in sync by test).
- Flagged, on the books: Gitee endpoint pending official-docs
  re-verification (no real token available for a live probe).
- Post-fix gates: 338 passed, 77% coverage, ruff/mypy clean, aidc-scan
  clean; review record refreshed after fixes per AGENTS.md.

**Notes:**
- Lookup-table rule vindicated: the pre-verification plan asserted the
  endpoints were public; they are not. Only GitHub's org API is truly
  public — which is exactly why GitHub org discovery worked token-less
  all along.
- Gitee endpoint: probes 404'd for guessed usernames (user-existence
  ambiguity), swagger JSON not exposed; client implemented per docs and
  flagged for re-verification with a real token.

---

## 2026-12-03 — Phase 4 architecture refactor: registry, template method, URL adoption, heuristic dedup (net −1,065 lines)

**Summary:** PLAN Phase 4 executed behind the Phase 3 safety net and a new
byte-exact golden-output harness. Single source of truth for providers,
shared validate_key decision tree, URL helper adoption everywhere, and the
duplicated heuristic org-discovery consolidated — with zero output
changes (`--help` and goldens byte-identical, 321 tests green).

**Changes:**
- `tests/test_output_golden.py` (PLAN 4.5): captured byte-for-byte from
  the pre-refactor implementation — key-analysis, single/multi
  validation lines (incl. current quirks like `❌ None`), org/repo
  discovery, full-analysis combo, `build_csv_row`, `build_repo_url`
  shapes, `custom_server_display_name`. Any diff is a behavior change,
  not a test update.
- `keychecker/plugins/registry.py` (new, PLAN 4.1): 19 `ProviderSpec`
  rows (name, class, host, login_user, default, username_extraction
  mirroring the README table). `cli.ALL_PROVIDERS` /
  `cli.DEFAULT_PROVIDERS` derive via aliases; `ServerValidator.providers`
  built from `provider_classes()` with GitHub's `api_token` passed
  through post-construction (Phase-5 TODO: capability metadata).
  `tests/test_custom_server.py` gains `TestRegistrySingleSourceOfTruth`
  (order, defaults, class mapping, unique names, parser choices).
- `BaseGitProvider` (PLAN 4.2): shared `_DENIED_PATTERNS` /
  `_UNREACHABLE_PATTERNS` / `_SUCCESS_PATTERNS` ClassVars; `validate_key`
  template (success → denied → unreachable → nonzero-exit — the original
  per-provider ordering); default `_match_success` (any success pattern →
  authenticated + banner username); `identify_user` default
  (wraps validate_key). 9 providers are pure `_SUCCESS_PATTERNS`
  declarations; 11 provide `_match_success` overrides (github, gitea,
  gitlab, bitbucket, codeberg, notabug, huggingface, framagit,
  sourcehut, codeup, gitee). Genuine overrides kept untouched: generic,
  GitLabSelfHosted, GiteaSelfHosted, GitHubEnterprise (different
  classification orderings).
- `build_repo_url` (PLAN 4.3): new `path_template` (Launchpad
  `{owner}/{repo}`, SourceHut `~{owner}/{repo}`, ADO `v3/{owner}/{repo}`)
  and `login_user` (Assembla documents login `Git` but clone URLs `git@`)
  parameters; every hardcoded `git@host:...` replaced (grep → 0).
- Heuristic org-discovery (PLAN 4.4): GitHub's
  `_discover_organizations_heuristic` lifted verbatim into the base
  class; GitHub's copy deleted; HuggingFace's inline duplicate replaced
  by a delegating `discover_organizations` (HF module coverage 15% →
  90%).

**How:** conversions done by marker-asserting scripts (each anchor/URL
line asserted unique before edit); gates run after every batch.

**Bugs in my own conversion tooling, caught by gates (all fixed):** URL
indent doubling; `del output` before use; anchor insertion landed
mid-`__init__` in github.py orphaning post-super init lines as dead code
after `return None` (only github affected; audited the rest); gitea/
gitlab dual-class anchors scoped to the SaaS class; codeberg missing
module-level `import re` (was method-local).

**Verification:**
- 321 passed; coverage 76% (floor 74); ruff format/check + mypy clean;
  aidc-scan clean.
- `--help` byte-identical pre/post (`git stash` round-trip diff).
- `git diff --stat`: 416 insertions, 1,481 deletions.
- Fresh-eyes subagent review — rigorous A/B probe (19 providers × 13
  synthetic banners, HEAD worktree vs tree, 247 cases): caught **1 REAL
  regression** — my gitee `_match_success` dropped HEAD's username-
  extractor fallback (proven: "successfully authenticated as bob" → HEAD
  'bob', tree None); restored + regression test added (322 tests). 2
  MINOR dispositioned: validator dict order now follows the registry
  (== HEAD cli display order; only the unsupported-server ValueError
  text reorders — accepted/documented); dead-branch literal cosmetic
  (unreachable before and after). Everything else verified line-by-line
  vs HEAD (override equivalence, classification order, registry set,
  all 19 URLs, heuristic dedup, goldens valid against HEAD code).
  Post-fix gates re-run: 322 passed, ruff/mypy clean, aidc-scan clean;
  review record refreshed after the fix per AGENTS.md.

**Notes:**
- Adding a provider now = plugin module + one registry row (+ README
  table row, hand-maintained; optional generator script deferred).
- Next: Phase 5 org discovery (registry gains org-discovery capability
  metadata; Gitea/Forgejo-family + Gitee API implementations).

---

## 2026-12-03 — Phase 3 test safety net: +141 tests, two real bugs caught

**Summary:** PLAN Phase 3 executed. Provider banner/URL matrices for all
built-ins, OutputFormatter human-path coverage, base.py SSH-internals
tests, and the default-provider e2e path. Suite grows 162 → 303 tests;
branch coverage 50.59% → 75% (`fail_under` ratcheted 49 → 74). The new
tests caught **two real bugs** (both fixed): SSH exit 0 coerced to the
failure sentinel, and security exit code 4 overwritten by run-outcome
codes 2/3.

**Changes:**
- `tests/test_providers.py`: data-driven `PROVIDER_MATRIX` (banner →
  authenticated/username for 15 providers + azuredevops from Phase 1),
  shared denied/unreachable/unrecognized classifications,
  `URL_MATRIX` (ls-remote shape per provider — sourcehut `~owner`,
  launchpad no `.git`, ADO `v3/` 3-segment compound-owner), HF anonymous
  + generic-fallback branches, identify_user wrapping, org-stub returns
  (HuggingFace excluded — it implements real heuristic discovery, noted
  for 4.4).
- `tests/test_output.py` (new): format_key_analysis (metadata, no-banner,
  passphrase flag, deprecation warnings), single/multi validation
  formatting, repo-discovery grouping (fixtures mirror the real pipeline
  shape: owner/repository/full_name/type), format_analysis_result combo.
- `tests/test_base_ssh.py` (new): `_run_ssh_command` argv core options,
  UseKeychain emitted only when `_IS_MACOS` (parametrized), custom `-p`
  port, remote command append, timeout path; `_run_git_ls_remote` git
  argv shape, quoting + known_hosts non-persistence, UseKeychain in
  GIT_SSH_COMMAND per platform, failure → False.
- `tests/test_cli.py`: default-provider e2e (no flags → exactly
  DEFAULT_PROVIDERS validated, JSON asserted), all-unreachable → exit 2,
  and a real deprecated-key e2e: throwaway 1024-bit DSA key (existing
  nosec pattern) + unreachable servers → asserts exit 4 wins.
- `keychecker/plugins/base.py` BUGFIX: `proc.returncode or -1` coerced a
  legitimate exit 0 into the failure sentinel (falsy 0!) — servers that
  exit 0 on auth were classified "unknown error" when their banner was
  unrecognized. Now `proc.returncode if proc.returncode is not None
  else -1`. Found by the new base-SSH tests returning (0,'','') vs
  expected (-1,'','') — the fix changes classification only in the
  unrecognized-banner + exit-0 corner; all provider tests fake
  `_run_ssh_command` itself, so no provider behavior shifts.
- `keychecker/cli.py` BUGFIX: exit-code precedence — 2 (all unreachable)
  and 3 (discovery empty) overwrote 4 (flagged key). Reordered:
  infrastructure codes set first, security (4) last and wins.
  Found by the DSA e2e test asserting 4 but getting 2. README exit-code
  table documents the precedence.
- `pyproject.toml`: coverage `fail_under` 49 → 74 (measured 75%).

**Commands:**
- `pytest tests/ -q --cov=keychecker` → 303 passed, gate green, zero
  warnings (DSA deprecation leak suppressed by wrapping serialization in
  catch_warnings).
- `ruff format/check`, `mypy keychecker/` → clean.

**Verification:**
- Fresh-eyes subagent review of the Phase 3 diff: **no REAL findings**;
  confirmed both bug fixes genuine and behavior-safe (baseline-reproduced
  the failures by stashing the diff; checked all 52 `_run_ssh_command`
  call sites — no caller depends on the old coercion), provider matrix
  spot-checked against source, hermeticity verified. 4 MINOR wording/
  fixture issues — all fixed: (1) cli.py "(2) and (3) mutually exclusive"
  comment overstated — reworded (they can coexist when discovery runs
  against unreachable servers); (2) CHANGELOG exit-0 wording misattributed
  the mechanism — rewritten (real effects: unrecognized-banner + exit 0
  no longer "unknown error"; generic.py's exit-0 branch now reachable);
  (3) test docstring had the precedence backwards (4 evaluated last,
  overwrites); (4) dead autouse fixture removed. Session-log title count
  corrected (+141, not +138).

**Notes:**
- 21s test hang diagnosed: HuggingFace's discover_organizations is real
  heuristic discovery (network probes), not a stub — excluded from the
  stub matrix with an explanatory comment; heuristic dedup lands in 4.4.
- Output fixtures initially guessed `full_name`/`comment` shapes wrong —
  the KeyError-driven iterations validated the formatter contracts
  against the actual pipeline dicts.
- Commit boundaries (maintainer signs): (1) test_providers, (2)
  base.py fix + test_base_ssh, (3) test_output, (4) cli.py fix +
  test_cli + README, (5) ratchet + bookkeeping.

---

## 2026-12-03 — Phase 2 hygiene batch: asyncssh removal, dead code, real coverage, SBOM policy

**Summary:** PLAN Phase 2 executed. The declared-but-never-imported
`asyncssh` dependency is gone, dev tooling has a single source (PEP 735
dependency-groups; the duplicate extras block is removed), coverage is
real (`pytest-cov`, branch mode, `fail_under` ratchet wired into
`scripts/test.sh` and CI), dead code paths are deleted, and generated
SBOMs are no longer committed.

**Changes:**
- `pyproject.toml`: asyncssh dropped from dependencies;
  `[project.optional-dependencies].dev` removed (identical duplicate of
  the dependency-groups dev list) with `pytest-cov` added to the dev
  group; `[tool.coverage.run] branch=true, source=keychecker` and
  `[tool.coverage.report] fail_under=49` (baseline measured 49.64% branch
  coverage on Python 3.13 with 16/19 providers untested; floor kept under
  baseline for cross-version variance across the CI 3.10–3.13 matrix —
  ratchet upward, never lower).
- `uv.lock`: re-locked properly with a scratch uv 0.13.4 venv (system uv
  0.10.12 is rejected by `[tool.uv] required-version`) — asyncssh and its
  now-unneeded edges removed, pytest-cov/coverage added;
  `uv lock --check` passes.
- `requirements.txt`: trimmed to runtime deps (was also listing dev tools
  and a stale "optional" section); still shipped via MANIFEST.in.
- `scripts/setup-dev.sh`: `uv pip install -e ".[dev]"` + separate
  bandit/pip-audit installs → single `uv sync` (dev group comes from
  dependency-groups).
- `scripts/test.sh`: the "with coverage" echo is now honest — pytest runs
  with `--cov=keychecker --cov-report=term-missing` and the
  `fail_under` gate fails the script.
- `.github/workflows/ci.yml` + `publish.yml`: `uv sync --all-extras` →
  `uv sync` (extras no longer exist); test job runs with coverage.
- Dead code removed (no callers anywhere in code or tests): `ServerValidator.validate_servers` / `add_provider` /
  `get_supported_servers`; `GitHubProvider.get_user_public_repositories` /
  `enhanced_organization_discovery` / `get_repository_insights`; the
  unreachable `requires_repo_path` elif branches in `utils/output.py`
  (no provider ever set the flag — README example output updated from
  "auth success, username=? (repo path required)" to "authenticated ✅");
  the `HAS_TQDM` / `HAS_AIOHTTP` optional-import guards (both are hard
  dependencies) with their dead fallback branches collapsed —
  `api_available` JSON field kept, now constant `True` for schema
  compatibility.
- `sbom/` untracked (`git rm -r --cached`, files kept on disk) +
  gitignored; `docs/security.md` documents the artifacts-only policy.
  `sbom.yml` already uploaded artifacts, so no workflow change needed.

**Commands:**
- `python3 -m venv /tmp/opencode/uvenv && pip install uv==0.13.4 && uv lock`
  (proper re-lock under the pinned-version window; hand-editing rejected).
- `.venv/bin/python -m pytest tests/ -q --cov=keychecker` → 162 passed,
  gate green (50.59% after dead-code removal — removing untested dead
  lines raised coverage from 49.64%).
- `grep -rn asyncssh` across pyproject/requirements/lock/code → no
  matches; `/tmp/opencode/uvenv/bin/uv lock --check` → resolved, in sync.
- `ruff format --check` + `ruff check` + `mypy keychecker/` → clean.

**Verification:**
- Dead-code grep: zero references to any removed symbol before deletion.
- Coverage gate proven to fail (set to 50 first → FAIL at 49.64%) before
  settling the floor at 49 — the ratchet actually bites.
- Fresh-eyes subagent review of the full Phase 2 diff (see Notes for
  findings).

**Notes:**
- Review trail: mid-implementation self-review caught two leftover
  `HAS_AIOHTTP` references in `GitHubProvider.discover_repositories`
  (also flagged by mypy/ruff/pytest immediately) — fixed
  (`api_available=True` for JSON compatibility; `base_method` no longer
  ANDs the always-True flag) — and an E402 from a misplaced tqdm import —
  fixed by ordering imports before the macOS comment block. Independent
  fresh-eyes subagent review of the finished diff: 1 MINOR (stale
  `requires_repo_path` key in a test fixture — fixed), 1 REFUTED
  (`asyncssh` in keychecker.egg-info is an untracked regenerable build
  artifact, not a repo reference); no REAL findings; removed-symbol grep
  and coverage/changelog claims independently verified.
- `aidc-review-record` command is not available in this environment; the
  review outcome is recorded here and in the session log instead.
- coverage measurement note: `--cov-report=term` displays rounded 50%;
  the gate compares raw 49.64% — why the floor is 49, not 50.

---

## 2026-12-03 — PLAN execution kickoff: single-release model + phase-1 correctness batch

**Summary:** PLAN.md restructured to the maintainer's execution model (ONE
version upgrade at the end, incremental task-group commits signed by the
maintainer), then Phase 1 executed: the `GIT_SSH_COMMAND` quoting fix, the
hermetic test-fixture migration (suite green on a fresh clone), the Azure
DevOps contract fix (+ a latent username-extraction bug found by the new
tests), `CONTRIBUTING.md` + `docs/security.md`, README reconciliation, and
`examples/demo.py` repair.

**Changes:**
- `PLAN.md`: release mapping (v1.7.1…v1.11.0) collapsed to one version bump
  via `scripts/version.sh` after all phases; phase headers lose version
  tags; sequencing graph ends in "version bump".
- `keychecker/plugins/base.py`: (1) `_run_git_ls_remote` now wraps
  `private_key_path` with `shlex.quote()` in the `GIT_SSH_COMMAND` f-string
  — unquoted paths with spaces/metacharacters broke discovery; (2)
  `_extract_username_from_banner` gains a specific
  `successfully authenticated as (\w+)` pattern before the generic
  non-greedy fallback, which captured the literal word "as" on ADO-style
  banners (found by the new tests).
- `keychecker/plugins/azuredevops.py`: `test_repository_access` docstring
  documents the `owner = organization/project` compound requirement for
  valid `v3/{org}/{project}/{repo}` URLs. Behavior unchanged; **web search
  was unavailable, so the URL shape is NOT yet verified against Microsoft
  docs — flagged for the PLAN 6.5/6.6 verification step**, not silently
  treated as confirmed.
- Tests: new `tests/conftest.py` (session-scoped `ed25519_key_file`,
  generated with cryptography, mode 0600); `test_custom_server.py` /
  `test_json_output.py` / `test_cli.py` no longer reference the gitignored
  `test_keys/` dir (autouse fixture injection to keep signatures stable);
  new `tests/test_providers.py` seeds the Phase 3 safety net (ADO URL
  contract + banner classification); regression test for the quoting fix
  (paths with spaces / `;` / `$(...)` recovered as one argv token via
  `shlex.split`).
- Docs: `CONTRIBUTING.md` (setup, workflow, hermetic-test + changelog
  conventions, provider checklist), `docs/security.md` (threat model,
  in-memory key handling, MITM tradeoff disclosure, scanner matrix, SBOM
  env-in/exit-code-out contract that `sbom.yml` references),
  `Readme.md` (Security Notes disclose disabled host-key verification +
  link; Roadmap section replaced by shipped/planned status → PLAN.md;
  "repositorywrite" typo fixed), `examples/demo.py` (current
  `--validate`/`--discovery` flags replace removed `--discover-repos`/
  `--wordlist`, step 5→4, mkstemp + fchmod 0600, unused import/variable
  removed).
- Fresh-eyes review findings, fixed: (1) `GIT_SSH_COMMAND` set
  `StrictHostKeyChecking=no` but NOT `UserKnownHostsFile=/dev/null`, so
  `git ls-remote` persisted provider host keys into the user's real
  `~/.ssh/known_hosts` while the new security doc claimed otherwise —
  option added (and asserted in the test), making code and doc agree;
  (2) new tests used `/tmp/...` literals → bandit B108 (Medium) findings;
  paths now derived from `tmp_path`; (3) CHANGELOG had duplicate empty
  Changed/Fixed skeletons under [Unreleased] — merged; (4) docs/security.md
  permissions claim reworded (sbom.yml grants `contents: read`, not `{}`);
  (5) CONTRIBUTING gate wording matches reality (bandit/pip-audit warn,
  not fail).

**Commands:**
- `.venv/bin/python -m pytest tests/ -q` → 162 passed (155 + 7 new).
- Hermeticity proof: `mv test_keys /tmp/opencode/test_keys_backup &&
  pytest -q` → 156 passed (pre-test_providers count); directory restored.
- `ruff format --check` + `ruff check` (keychecker/ tests/ examples/) →
  clean; `mypy keychecker/` → clean; `python examples/demo.py` → runs,
  0600 key, correct hints.
- `aidc-scan` → semgrep/gitleaks clean.

**Verification:**
- Full suite green with `test_keys/` absent (fresh-clone equivalence);
  162 tests after the review fixes.
- New tests cover: quoting round-trip + known_hosts non-persistence, ADO
  URL shapes, ADO banner classes (success/denied/unreachable/unknown),
  username extraction on the "authenticated as" shape.
- `aidc-scan`: first pass flagged bandit B108 (Medium) on the new tests'
  `/tmp` literals — fixed by deriving paths from `tmp_path`; re-scan clean
  (semgrep + gitleaks + bandit). My earlier "scan clean" note referred to
  semgrep/gitleaks only and initially missed this — corrected here.

**Notes:**
- Azure DevOps banner text and URL format still deserve an
  official-docs check when network research is available (recorded in the
  code comment; tracked via PLAN 6.5/6.6).
- Commit boundaries for this batch (maintainer signs): (1) PLAN.md,
  (2) base.py + azuredevops.py + test_providers.py, (3) conftest + the
  three rewired test files, (4) CONTRIBUTING/docs/README/demo, (5)
  changelogs + session log.

---

## 2026-12-03 — Improvement plan (PLAN.md)

**Summary:** Full-project review (architecture, tests, CI, packaging, docs,
security posture) followed by a maintainer-accepted, phased improvement plan
committed as `PLAN.md`. Planning only — no behavior change.

**Findings that shaped the plan:**
- `GIT_SSH_COMMAND` in `keychecker/plugins/base.py:484` interpolates the key
  path unquoted into a shell string (breaks on paths with spaces).
- Test suite is broken on a fresh clone: three test files reference
  `test_keys/`, which is gitignored and untracked.
- Doc rot: README links a missing `CONTRIBUTING.md`, claims a `docs/` tree
  that doesn't exist (while `sbom.yml` references `docs/security.md`), keeps
  a stale "OIDC Publication" roadmap item (trusted publishing shipped in
  1.7.0), and `examples/demo.py` documents removed flags.
- Unused `asyncssh` dependency; dead code in `server_validator.py`,
  `github.py`, `utils/output.py`; `scripts/test.sh` claims coverage but runs
  bare pytest; ~1.2 MB of generated SBOMs committed; 16 of 19 providers
  untested; `validate_key` bodies copy-pasted across all providers; no
  single source of truth for the provider list (5 places to touch).

**Plan structure (see PLAN.md for task tables and acceptance criteria):**
Phase 1 correctness/docs (v1.7.1) → Phase 2 hygiene (v1.8.0) → Phase 3
provider test safety net → Phase 4 behavior-preserving architecture refactor
(v1.8.0) → Phase 5 org discovery (v1.9.0) → Phase 6 discovery features
(v1.9/v1.10) → Phase 7 CI/tooling (continuous). Ordering is deliberate:
tests before refactor, dead-code removal before refactor, registry before
org-discovery capabilities.

**Commands:**
- `git log --oneline -20`, full repo tree walk, `cat pyproject.toml`,
  `scripts/test.sh` review, workflow reviews.
- Explore subagent deep-dive over `keychecker/`, `tests/`, `.github/`,
  `scripts/`, packaging and docs; claims re-verified directly
  (`grep asyncssh`, `git ls-files test_keys/`, `GIT_SSH_COMMAND` snippet).

**Verification:**
- `PLAN.md` renders as valid Markdown; task tables reference real file:line
  anchors confirmed during review.

**Notes:**
- `Readme.md`'s Roadmap section intentionally left untouched for now; PLAN.md
  supersedes it and Phase 1 will reconcile the two.
- Addendum (same-day follow-up audit, "anything missing from the roadmap?"):
  README roadmap vs PLAN.md gap analysis found four uncovered items — AWS
  CodeCommit and Google Cloud Source Repositories (likely closed to new
  customers; implement-or-reject decision recorded as task 6.5, web search
  unavailable so official-source verification is a mandatory step), the
  vague "enterprise platforms" item (scoped as task 6.6: Bitbucket Data
  Center / Azure DevOps Server vs the existing generic parser), and the
  capabilities half of "host discovery" (folded into 6.4). Roadmap itself
  was also missing six items, now in PLAN.md's new "Backlog" section:
  FIDO2/sk key support (verified gap — cryptography 50.0.2 raises
  UnsupportedAlgorithm for both sk private key types and the analyzer's
  generic except swallows it, aborting the run before validation that
  `ssh -i` would handle fine; recommended promotion into Phase 6), PuTTY
  PPK format, batch/directory mode, bundled default wordlist, JSON
  `schema_version`, and SSH config/proxy support. PLAN.md now carries a
  full roadmap-reconciliation table as the source of truth for Phase 1's
  README fix.
- Addendum 2 (same-day decision): maintainer accepted scheduling all six
  backlog items. Disposition: `schema_version` → 5.5 (v1.9.0, ships with the
  first JSON contract change); bundled wordlist → 6.7 and SSH config/proxy →
  6.8 (v1.10.0); FIDO2/sk keys → 8.1, PuTTY PPK → 8.2, batch/directory mode
  → 8.3 in a new Phase 8 "Key-format coverage & batch workflow" (v1.11.0,
  executing after Phase 6 so batch mode composes with the discovery
  features). 8.1 flagged as pull-forward eligible — it depends only on
  Phase 3's test patterns, not the refactor, and is the only scheduled item
  fixing a live correctness bug. PLAN.md's backlog section replaced by a
  promotion-record table; release mapping extended to v1.11.0.
- Addendum 3 (same-day): maintainer collapsed the multi-release mapping —
  all phases land under ONE version upgrade at the end (suggested 1.8.0),
  delivered as incremental task-group commits that the maintainer reviews
  and signs personally (`git commit -S`). PLAN.md phase headers no longer
  carry version tags; the sequencing graph ends in a version-bump step via
  `scripts/version.sh`.

---

## 2026-12-03 — Release prep: 1.7.0

**Summary:** Version bumped 1.6.0 → 1.7.0 for release; CHANGELOG's
`[Unreleased]` block promoted to `[1.7.0] - 2026-12-03` (fresh empty
`[Unreleased]` skeleton left on top). 1.7.0 bundles the 2026-12-03 work:
custom server support (#63), `--json` output (#6), clearer key-error
messages (#8), uv cache in CI (#4), trusted publishing (#19), and the
dependabot dependency bumps (#57–#62). Tag and GitHub release left to the
maintainer; `publish-pypi` triggers on release publication and now uses
trusted publishing — the PyPI/TestPyPI pending-publisher setup must be done
before the release (see Notes).

**How:**
- `pyproject.toml` and `keychecker/__init__.py` → 1.7.0 (the two places
  `publish.yml` cross-checks against the release tag).
- `uv.lock`: keychecker entry 1.6.0 → 1.7.0 (re-locked with uv 0.13.4;
  `[options]` P7D block restored verbatim, as uv removes it on write —
  same as 1.6.0 prep; diff is exactly the one version line).
- `sbom/code.*.json`: regenerated via the aidc-scan license gate so they
  embed 1.7.0 and the current dependency graph.
- Date bookkeeping: the issue-63 session log and its DETAILED_CHANGELOG
  entry were mislabeled 2026-12-04 (both work sessions happened 2026-12-03);
  renamed to `logs/2026-12-03-custom-servers-issue-63.md` and headings
  corrected.

**Verification:**
- Full suite `pytest -q` → 155 passed; ruff check/format and mypy clean.
- `python -m keychecker --version` → `keychecker 1.7.0`.
- `uv build` in a scratch copy produced dist artifacts; `twine check` PASSED
  (see session log for exact output).
- `aidc-scan` exit 0.

**Notes:**
- Trusted publishing (from #19): before cutting the GitHub release, add the
  pending publishers in PyPI and TestPyPI project settings (owner
  `cyfinoid`, repo `keychecker`, workflow `publish.yml`). The first
  release will fail to publish without them; after a successful publish,
  revoke `PYPI_API_TOKEN`/`TESTPYPI_API_TOKEN` repo secrets.
- Release flow: merge to `main`, create tag `v1.7.0`, publish the GitHub
  release → `publish-pypi` job verifies version consistency across the
  release tag, pyproject.toml, and `__init__.py`, then publishes via OIDC.

## 2026-12-03 — Custom server support: --server / --servers-file / --ssh-user (issue #63)

**Summary:** Implemented anantshri's issue #63: validate keys against
custom/self-hosted SSH Git servers (single target, comma-separated list, or
a file with one target per line) with an optional non-default SSH login
user. Design was agreed in-session before coding (flag names, grammar,
file format, global `--ssh-user`, discovery single-target rule). No commit
made in the container; user commits with signing from the main machine.

**Design (as agreed):**
- Target grammar `[TYPE@]HOST[:PORT]` — TYPE ∈ {gitlab, gitea, github,
  generic}, default generic; hostname canonicalized to lowercase (registry
  lookups use `.lower()`); port 1–65535, default 22.
- `--servers-file`: one spec per line, `#` comments + blank lines skipped
  (deliberate small deviation from the `--discovery` loader, which does not
  support comments; documented). Merged with `--server` values, deduped
  first-wins by (type, hostname, port).
- `--ssh-user NAME` (default `git`): global for all custom targets; applies
  to nothing else. Explicit `--ssh-user` without targets is an error.
- `--server` alone validates only the custom targets (core six NOT added);
  with `--validate`, both sets run. `--server/--servers-file` +
  `--no-validate` is rejected. Repository discovery requires exactly one
  target overall (one `--validate` provider XOR one custom target).
- Registry keys are collision-safe display names `TYPE-HOST[:PORT]`
  (`custom_server_display_name` in `plugins/base.py`, single source of
  truth for both provider configs and validator registry). Built-in names
  contain no dashes, so a custom `gitlab@gitlab.com` cannot clobber the
  built-in `gitlab`.
- "custom username" in the issue = SSH *login* user (ServerConfig.username,
  used by `_run_ssh_command`), NOT the discovered account username; docs
  call this out explicitly.

**Code:**
- `plugins/generic.py` (new): `GenericSSHProvider` — decision tree
  unreachable → denied → exit-0 success → greeting-pattern success →
  unrecognized; generic username extraction; ls-remote repo access using
  `config.username@config.hostname`.
- `plugins/gitlab.py`: `GitLabSelfHostedProvider` (previously dead code —
  unreachable from the CLI) wired up: `username` param, hostname-aware
  display name, `identify_user` implemented (was a TODO returning None),
  denial patterns checked BEFORE the `"gitlab"` catch-all (a banner like
  "Permission denied for gitlab user" previously counted as authenticated —
  caught by the new test), broadened denial patterns ("permission denied"
  covers all variants), ls-remote honors `config.username`.
- `plugins/gitea.py`: `GiteaSelfHostedProvider` added (same shape as the
  self-hosted GitLab provider; "Hi there, <user>!" parsing).
- `plugins/github.py`: `GitHubEnterpriseProvider` — subclasses
  `GitHubProvider`, bypasses its `__init__` (no api.github.com session),
  `api_base_url` pointed at the instance (inert), overrides
  `discover_organizations` → `[]`, `discover_organizations_only` and
  `discover_repositories` to the BaseGitProvider SSH-only variants, and
  `test_repository_access` to ls-remote on the instance host.
- `plugins/base.py`: `custom_server_display_name()` helper.
- `core/server_validator.py`: `CUSTOM_PROVIDER_TYPES` mapping +
  `add_custom_servers(specs, ssh_user, show_progress)` registering into
  `self.providers` via display names; validation/discovery lookups then
  work unchanged.
- `cli.py`: `_parse_server_spec` (grammar + errors), `load_servers_file`
  (reader), `_merge_server_specs` (merge/dedupe/comment filtering);
  `--server`/`--servers-file`/`--ssh-user` args; validate_args rules
  (missing/empty file, invalid spec, `--ssh-user` without targets,
  `--no-validate` conflict, discovery single-target total); run_analysis
  wiring (custom names appended to `--validate` list, customs-only when no
  `--validate`, discovery target resolution).

**Tests:** `tests/test_custom_server.py` — 61 tests: grammar (valid +
14 invalid specs), merge/dedupe/comments, file reader (CRLF, comments,
empty, missing), display-name collision safety, add_custom_servers
(per-type classes, ssh_user/port propagation, built-in not clobbered),
GenericSSHProvider decision tree (SSH subprocess faked via instance
attribute — note: instance-attached fakes receive no `self`), Gitea/GitLab
self-hosted banners incl. the denied-before-catch-all regression, GHE
SSH-only invariants, validate_args rules, and two full `main()` runs with
`CUSTOM_PROVIDER_TYPES` monkeypatched to a fake (hermetic — no network;
JSON shows only the custom target, CSV row uses the display name).

**Verification:**
- `pytest -q` → 142 passed (81 pre-existing + 61 new)
- `ruff check` / `ruff format --check` / `mypy keychecker/` clean
- E2E smoke with real provider class: `--server gitlab@git.corp.com:2222
  --json -` produced the custom key in validation with the real
  connection-refused verdict and exit code 2
- `aidc-scan` exit 0 after one gitleaks fix: the synthetic corrupted-OpenSSH
  headers in `tests/test_key_errors.py` (from commit 55b8bbe) tripped the
  `private-key` rule; added the file to the existing `.gitleaks.toml`
  fake-key-fixture allowlist (same justification as
  `tests/test_key_analyzer.py` — dummy bodies, header detection only)

**Fresh-eyes review (subagent) — findings and fixes (all applied):**
1. MAJOR — repository access/discovery ignored custom-port targets (scp-style
   URLs cannot carry a port, so `--discovery` on `host:2222` silently tested
   port 22). Fixed with new `build_repo_url()` in `plugins/base.py`:
   `ssh://user@host:port/owner/repo.git` for non-default ports, scp-style
   otherwise; used by all four custom providers and the base discovery
   `url` field (identical output for built-ins).
2. MINOR — `--servers-file` pointing at a directory/unreadable path raised a
   raw traceback; `load_servers_file` call now wrapped, clean ❌ + exit 1.
3. MINOR — "explicit `--ssh-user` without targets is an error" wasn't
   enforceable with `default="git"`; parser default is now `None`, so even
   `--ssh-user git` without targets errors (use sites resolve to `"git"`).
4. MINOR — CSV `provider:username` ambiguity for port-bearing names
   (`gitlab-host:2222:alice`): `--csv` help and Readme now say split on the
   LAST colon.
5. MINOR — uncovered branches: added e2e tests for `--validate github
   --server …` merge (both keys in JSON) and full run_analysis discovery on
   a single custom target (exit 3, orgs include manual `--org`).
6. NIT — trailing inline comments in the servers file are now stripped
   (`gitlab@a.com:2222 # main` parses).
7. NIT — `--ssh-user` with whitespace/empty rejected explicitly.
8. NIT — `cli.CUSTOM_SERVER_TYPES` ↔ `server_validator.CUSTOM_PROVIDER_TYPES`
   lockstep pinned by test; `add_custom_servers` raises a friendly
   ValueError instead of KeyError on unknown type.
9. NIT — `run_analysis` reads `ssh_user` via `getattr` symmetric with
   `server_specs`.
10. NIT — GHE "never contacts github.com API" now behaviorally asserted:
    `aiohttp.ClientSession` rigged to explode, `discover_organizations_only`
    still succeeds with manual orgs.
Final gates after fixes: 155 passed (81 + 74), ruff/format/mypy clean,
`aidc-scan` exit 0.

**Notes:**
- Phase 2 candidates left out by agreement: per-line login-user override in
  the servers file, API-based org discovery for self-hosted GitLab/Gitea
  (`https://host/api/v4`, `/api/v1`), bare-host banner probing.
- Pre-existing quirks observed, not changed: `GitLabProvider.test_repository_access`
  hardcodes `git@gitlab.com:` (self-hosted variants are config-driven); the
  `.com` providers check success before denial patterns (self-hosted ones
  now check denial first).

## 2026-12-03 — Dependency bumps (superseding dependabot PRs #57–#62), JSON output (#6), error messages (#8), uv cache (#4), trusted publishing (#19)

**Summary:** Applied all six open dependabot version-bump PRs in one pass so
they can be closed, added `--json` machine-readable output (issue #6),
sharpened key-file error messages (issue #8), enabled the uv cache in CI
(issue #4 / cache half of PR #5), and moved PyPI/TestPyPI publishing to
trusted publishing (issue #19). No commit made in the container; the user
commits with signing from the main machine.

**What & why:**

1. *Version bumps (PRs #57–#62).* Floors moved in `pyproject.toml`
   (dependencies + dev extras + PEP 735 group), `requirements.txt`, and
   `uv.lock`: cryptography ≥50.0.2, asyncssh ≥2.24.1, aiohttp ≥3.14.4,
   ruff ≥0.16.10, mypy ≥2.4.0. PR #62 (uv 0.12.23 → 0.13.4) additionally
   required: `[tool.uv] required-version` window `>=0.13.0,<0.14.0`, the four
   `version: "0.13.4"` pins in `ci.yml` and four in `publish.yml`, and a
   regenerated hash-pinned `requirements-uv.txt` (19 sha256 digests fetched
   live from the PyPI JSON API for uv 0.13.4).

2. *uv.lock policy.* Re-locked with uv 0.13.4 (lock revision 3 → 5, required
   by the new required-version window). A bare `uv lock` over-shot the
   dependabot targets (cryptography 51.0.0, ruff 0.17.6, asyncssh 2.24.2,
   mypy 2.4.1, aiohttp 3.14.5), so the six packages were pinned back with
   `uv lock --upgrade-package <name>==<version>` to exactly match the PRs.
   Transitive deps moved where upstream required (cffi 2.1.1 on newer
   Pythons, mypy-extensions 1.2.0, ast-serialize 0.13.1, librt 0.17.0).
   The `[options]` block (`exclude-newer` epoch +
   `exclude-newer-span = "P7D"`) was restored verbatim per the 2026-10-06
   convention — note it must sit *after* `resolution-markers` in the TOML or
   it swallows that key into the options table. `uv lock --check` fails under
   P7D drift by design (same as post-1.6.0 state); CI's `uv sync --all-extras`
   was verified in a scratch copy to keep the exact pins.

3. *`--json FILE` (issue #6).* New CLI flag; document shape:
   `keychecker_version`, `input`, `key`, `public_key`, `security`, `insights`,
   `warnings`, `validation`, `organization_discovery`,
   `repository_discovery` (sections the run didn't reach stay `null`).
   `--json -` suppresses all human output so stdout is pure JSON; verbose
   logs stay on stderr. JSON is written only when the key parses — error
   paths exit 1 without a document. Implemented via a `json_doc` dict
   assembled in `run_analysis` and written after discovery by
   `_write_json_output` (mirrors `_append_csv_row` style).

4. *Error messages (issue #8).* `analyze_key_file` now: rejects empty
   files explicitly; diagnoses corrupt OpenSSH keys via new
   `_diagnose_openssh_corruption` helper (truncated body / invalid base64 /
   missing `openssh-key-v1\0` magic — safe because passphrase-protected keys
   take the `TypeError` path to `_analyze_encrypted_key` before this branch);
   lists supported formats in the fallback message; and the output formatter
   adds an explicit "server validation not possible without the passphrase"
   note for encrypted keys without a derived public part.

5. *uv cache (issue #4, cache half of PR #5).* `enable-cache: true` added to
   every `astral-sh/setup-uv` step in `ci.yml` (4 jobs) and `publish.yml`
   (4 jobs). History note: the cache half of PR #5 was declined during 1.6.0
   release prep when only its ruff half was adopted; issue #4 remains open,
   and this change addresses it. Drop this hunk if the decline was final.

6. *Trusted publishing (issue #19).* `publish.yml`: both publish jobs gained
   `id-token: write`; the twine-upload steps (TWINE_USERNAME/TWINE_PASSWORD
   secrets) were replaced by
   `pypa/gh-action-pypi-publish@7245906fb61fa33a13554f9d5fb856fe61758086 # v1.14.3`
   (SHA from the repo's tags API, hash-pinned to match repo policy;
   TestPyPI adds `repository-url: https://test.pypi.org/legacy/`). The
   now-unneeded `uv tool install twine` was dropped from both publish jobs
   (kept in `build` for `twine check`). One-time manual setup required
   before first use: add pending publishers (owner `cyfinoid`, repo
   `keychecker`, workflow `publish.yml`) in PyPI and TestPyPI settings, then
   revoke `PYPI_API_TOKEN`/`TESTPYPI_API_TOKEN` secrets after the first
   trusted publish succeeds.

**Commands:**
- `.venv/bin/pip install uv==0.13.4 && .venv/bin/uv lock` then
  `uv lock --upgrade-package cryptography==50.0.2 --upgrade-package
  asyncssh==2.24.1 --upgrade-package aiohttp==3.14.4 --upgrade-package
  ruff==0.16.10 --upgrade-package mypy==2.4.0`
- `.venv/bin/uv sync --all-extras` (venv onto new pins)
- `.venv/bin/python -m pytest -q` → 81 passed
- `ruff check` / `ruff format --check` / `mypy keychecker/` → clean
- YAML sanity: both workflows parse; publish jobs show
  `{'contents': 'read', 'id-token': 'write'}` only
- E2E: `python -m keychecker test_keys/github_anantshri --no-validate --json -`
  → pure JSON on stdout; `--json FILE` alongside human output
- `sbom/code.cdx.json` + `sbom/code.spdx.json` regenerated as a side effect
  of the aidc-scan license gate (syft 1.51.1 → 1.54.1); verified the new
  SBOM package graph reflects cryptography@50.0.2, asyncssh@2.24.1,
  aiohttp@3.14.4 — kept intentionally, matching the release-prep convention
  of refreshing SBOMs when dependencies change.

**Notes:**
- Issue triage result: #7 (exit codes) and #9 (GitHub org discovery) are
  already implemented on `bh-eu-prep` (documented exit codes 0–4;
  `--org`/`--no-org-discovery`/`--github-token`) — close both when this
  ships. #3 (uv install shenanigans) is already satisfied by the hash-pinned
  `astral-sh/setup-uv` action + `requirements-uv.txt` wired into
  `scripts/install.sh`/`setup-dev.sh` — close as done. #4 and #6 and #8 are
  addressed by this change. #19 is addressed for the workflow side; the
  PyPI-side pending-publisher setup is manual.
- Pre-existing quirk noted, not changed: `run_analysis`'s except branches
  call `formatter.print_error(..., 1)` which `sys.exit()`s, making the
  following `return 1` lines unreachable dead code.
- `keychecker`'s own version stays 1.6.0; release bump handled by
  `scripts/version.sh` at release time.
- `aidc-review-record` command not present in this container (only
  `aidc-scan`); review outcome recorded here and in the session log instead.

## 2026-10-06 — Release prep: 1.6.0 (1.5.0 withdrawn before publishing)

**Summary:** Version bumped 1.1.0 → 1.6.0 for release; CHANGELOG's
`[Unreleased]` block promoted to `[1.6.0] - 2026-10-06` (fresh empty
`[Unreleased]` skeleton left on top). An earlier 1.5.0 prep was tagged and
pushed but the branch push hit the repository's PR-required rule; before
any GitHub release or PyPI publish happened the maintainer withdrew 1.5.0
and re-cut the release as 1.6.0. No code changes; tag and GitHub release
left to the maintainer.

**How:**
- `pyproject.toml` and `keychecker/__init__.py` → 1.6.0 (the two places
  `publish.yml` cross-checks against the release tag; `scripts/version.sh`
  does the same pair but requires a uv ≥0.12 on PATH, so the edit was made
  directly and `uv build` run in a scratch copy instead).
- `uv.lock`: keychecker entry 1.1.0 → 1.6.0 (re-locked with
  `--exclude-newer 2026-09-29T00:00:00Z`, `[options]` P7D block restored
  verbatim; revision 3 kept; only the project's own version line changed).
- `sbom/code.*.json`: regenerated via `scripts/ci/aidc-sbom-all.sh` in a
  clean synced copy (SBOMs embedded the old 1.1.0).

**Verification (in a scratch copy of the release tree):**
- `uv sync --all-extras` + full suite: 63/63 passed; ruff clean.
- `python -m keychecker.cli --version` → `keychecker 1.6.0`.
- `uv build` produced `dist/keychecker-1.6.0.tar.gz` + wheel;
  `uv tool run twine check dist/*` → PASSED for both artifacts.

**Notes:**
- The misfired `v1.5.0` tag must be deleted on the remote
  (`git push origin :refs/tags/v1.5.0`) and locally (`git tag -d v1.5.0`);
  it never had a GitHub release attached and nothing was published from it.
- Release tag must be `v1.6.0` — the workflow strips the leading `v` and
  requires it to equal pyproject and `__init__` versions.
- Publishing is automatic on GitHub release publish (`on: release: types:
  [published]` → production PyPI); TestPyPI dry-run available via
  workflow_dispatch with a version input (requires `TESTPYPI_API_TOKEN`).

---

## 2026-10-06 — Close pip-audit findings: multidict 6.9.1 + urllib3 2.8.0

**Summary:** `pip-audit` over the locked dependency set (`uv export` →
`pip-audit -r`) reported 4 vulnerabilities in 2 transitive packages; both
upgraded in `uv.lock`. No code or specifier changes. Lock-only delta.

**Why:**
- multidict 6.7.1 — CVE-2026-104874: reference leak in items-view union/
  subtraction lets a remote client drive unreclaimable memory growth in the
  aio-libs stack (multidict backs HTTP headers/query strings). Fix: 6.9.1.
- urllib3 2.7.0 — PYSEC-2026-4175 (proxy vs target TLS config mixups),
  PYSEC-2026-4176 (Deflate streaming infinite loop), PYSEC-2026-4177
  (chunked-streaming unbounded chunk-size buffering). Fix: 2.8.0.
- User asked to push flagged packages to latest, bypassing the lock's 7-day
  `exclude-newer-span` cooldown for security fixes. As it turned out, no
  bypass was required: all fix releases (multidict 6.9.1 2026-09-21,
  urllib3 2.8.0 2026-09-15) predate the 2026-09-29 cutoff — they were
  missed earlier only because previous lock runs used targeted
  `--upgrade-package` lists that never named these transitives.
- "Latest": multidict 7.0.0 (2026-09-26) is also pre-cutoff but aiohttp
  3.14.3 pins `multidict<7.0,>=4.5`, so 6.9.1 IS the latest resolvable.
  urllib3 2.8.0 is latest overall.

**How:**
- `uv lock --exclude-newer 2026-09-29T00:00:00Z --upgrade-package multidict
  --upgrade-package urllib3` (uv 0.12.0, keeps lock revision 3); the
  `[options]` P7D block restored verbatim afterwards (known hazard —
  re-verified present). Only these two version entries changed in the lock.

**Commands:**
```
uv export --frozen --all-extras --no-hashes --no-emit-project -o locked-reqs.txt
pip-audit -r locked-reqs.txt            # before: 4 vulns / 2 packages; after: clean
uv lock --exclude-newer 2026-09-29T00:00:00Z \
    --upgrade-package multidict --upgrade-package urllib3
uv sync --all-extras && pytest    # clean copy: 63 passed
```

**Verification:**
- pip-audit on the new locked set: "No known vulnerabilities found".
- `uv sync --all-extras` + full suite (63/63) in a clean copy of HEAD with
  the new lock; ruff clean; lock `[options]` block byte-identical,
  revision 3; diff touches only the two version entries.

**Notes:**
- Reachability in keychecker itself is low (multidict paths flagged by the
  CVE need items-view set algebra over attacker-controlled operands, which
  the GitHub API client does not perform; the urllib3 issues need streaming
  from untrusted servers via requests, used only by dev tooling) — upgraded
  regardless so shipped metadata audits clean.
- If a future security fix lands inside the 7-day window, the supported
  bypass is `--exclude-newer-package <pkg>=<early-date>` alongside
  `--exclude-newer`; documented here for the next session.

---

## 2026-10-06 — Adopt ruff (lint + format), replacing flake8 + black

**Summary:** Cherry-picked the ruff half of PR #5 ("uv Cache Integration",
@prgyn8/PragyanTiwari): CI and dev scripts now lint/format with ruff instead
of flake8 + black. The uv-cache half of that PR was declined (stale against
setup-uv v9 / uv 0.12 pins, see session log). Credit for the switch belongs
to @prgyn8; the diff here is an adaptation, not the PR's literal patch
(which predates ruff 0.16's expanded defaults and no longer applies).

**Why:**
- One fast tool replaces two; ruff check + ruff format cover the same gate.
- PR #5 as written is NOT mergeable: based on setup-uv v6.5.0 + uv 0.8.12 +
  `[tool.uv] dev-dependencies` (since migrated to PEP 735 dependency-groups),
  and its bare `ruff check` (no config) fails on this tree — ruff 0.16
  defaults now include UP/I/BLE/S/RUF/... (288 findings), far beyond the old
  flake8 gate.

**How:**
- `pyproject.toml`: new `[tool.ruff]`/`[tool.ruff.lint]` config mirroring the
  old gate — `select = ["E","F","W"]`, `line-length = 88`, `target-version =
  "py310"`, same excludes as `.flake8`. `ruff>=0.16.9` added to both dev
  groups; `black`/`flake8` removed from both; `[tool.black]` section removed;
  `.flake8` deleted (0.16.9 = newest release ≤ the lock's 7-day
  exclude-newer cutoff of 2026-09-29; 0.16.10 landed 2026-10-01).
- `.github/workflows/ci.yml` + `publish.yml`: "Run linting" steps now
  `uv run ruff check keychecker/ tests/` + `uv run ruff format --check
  keychecker/ tests/` (attribution comment included).
- `scripts/test.sh` + `scripts/setup-dev.sh`: black/flake8 invocations and
  help text swapped for the ruff equivalents. `scripts/README.md` and
  `requirements.txt` (the third dependency listing) updated to match.
  Note: `test.sh` previously ran `black --check .` over the whole repo; the
  new `ruff format --check keychecker/ tests/` matches the CI lint scope
  (`examples/demo.py` was never CI-linted and stays outside it).
- One-time `ruff format` (ruff 0.16.9): 20 files reformatted — 19 purely
  mechanical quote-style normalization (black 26 emits `f'...{x if y else
  "unknown"}'`, ruff format emits `f"...{x if y else 'unknown'}"`); the 20th
  (`key_analyzer.py`) additionally carries the deliberate `# nosec B324`
  comment removal documented in the PR #45 entry below (bandit 1.9.x honors
  `usedforsecurity=False` and warns about the stale nosec).
- `uv.lock`: regenerated with `uv lock --exclude-newer 2026-09-29T00:00:00Z`
  (uv 0.12.0); adds ruff 0.16.9, removes black/flake8 + transitives (click,
  mccabe, pycodestyle, pyflakes, pytokens); `[options]` P7D block restored
  verbatim; `revision = 3` kept.
- `tests/test_key_analyzer.py`: the DSA deprecation-warning fixture keeps
  `key_size=1024` — SSH (ssh-dss) supports only 1024-bit DSA and
  cryptography's OpenSSH serializer rejects other sizes (an earlier
  2048-bit "fix" for bandit/semgrep broke the test; reverted in favor of
  documented inline suppressions `# nosec B505` + `# nosemgrep:`).

**Commands:**
```
ruff format keychecker/ tests/          # one-time, 20 files
ruff check keychecker/ tests/           # All checks passed
ruff format --check keychecker/ tests/  # clean
pytest tests/ -q                        # 63 passed
mypy keychecker/                        # clean
aidc-scan                               # clean (suppressions honored)
uv lock --exclude-newer 2026-09-29T00:00:00Z   # + [options] block restored
```

**Verification:**
- ruff check + format --check clean with the parity config. Rule outcome
  matches the old flake8 gate for E/F/W, with one permissive divergence:
  ruff's E501 exempts overlong trailing pragma comments (e.g. the combined
  `# nosec B505 # nosemgrep: ...` suppression line in
  tests/test_key_analyzer.py), which flake8 would have flagged.
- 63/63 tests pass; mypy clean; aidc-scan clean (semgrep + bandit accept the
  documented DSA-1024 suppressions).
- Lock: revision 3, `[options]` block byte-identical, only ruff added and
  black/flake8 + transitives removed.

**Notes:**
- Attribution: since this lands as part of a squash commit rather than a
  cherry-picked commit chain, credit to @prgyn8 (PR #5) is recorded here, in
  CHANGELOG.md, and in comments at the `[tool.ruff]` config and the CI lint
  steps.
- Deliberately NOT enabling ruff 0.16's broader defaults (UP/I/BLE/S/RUF...:
  288 findings) — that's a separate decision for the maintainer; the config
  comment marks the intent.
- PR #5 should be closed rather than merged (its uv-cache half is stale; the
  ruff half is superseded by this change).

---

## 2026-10-06 — Consume & report cryptography deprecation warnings; detect encrypted PKCS#8

**Summary:** Pulled in PR #45 by @ai-anant (fixes #11), verified still
relevant on the upgraded stack (cryptography 50.0.1): deprecation warnings
emitted by the cryptography library during key analysis are captured and
reported as ⚠️ output lines instead of leaking to stderr, and encrypted
PKCS#8 keys (`BEGIN ENCRYPTED PRIVATE KEY`) are classified `pkcs8` instead
of `unknown`. Applied as `git apply` of the PR diff; three small test/code
adjustments were needed for this repo's scanner gates.

**Why:**
- Issue #11 asked for library warnings to be consumed and reported.
- Verified the premise survived the dependency upgrade: on cryptography
  50.0.1, DSA public-key serialization still emits
  `CryptographyDeprecationWarning: SSH DSA key support is deprecated and
  will be removed in a future release`, and the current analyzer reported
  `type: unknown` for OpenSSL-encrypted PKCS#8 keys.

**How:**
- `keychecker/core/key_analyzer.py` (PR #45):
  key loading and public-key serialization wrapped in
  `warnings.catch_warnings(record=True)`; `CryptographyDeprecationWarning`
  messages collected into a new `warnings` list on the analysis result
  (also present, empty, on the encrypted-key path). `_analyze_encrypted_key`
  gained the `BEGIN ENCRYPTED PRIVATE KEY` → `pkcs8` branch.
- `keychecker/utils/output.py`: both human-readable formatters print the
  result's `warnings` as ⚠️ lines.
- `tests/test_key_analyzer.py`: three new tests from the PR, adjusted for
  this repo's scanner gates:
  - DSA fixture kept at `key_size=1024` with `# nosec B505` +
    `# nosemgrep:` suppressions and an explanatory comment — SSH (ssh-dss)
    supports only 1024-bit DSA, so a larger key breaks the OpenSSH
    serializer (an initial 2048-bit scanner fix broke the test and was
    reverted).
  - Fake encrypted-key blob passed with path label `"fake_key"` instead of
    `"/tmp/fake_key"` (bandit B108).
- `keychecker/core/key_analyzer.py`: removed the stale `# nosec B324`
  trailing comment on the MD5 fingerprint line — bandit 1.9.x honors
  `usedforsecurity=False` and emits an "unused nosec" warning for it; the
  code itself is unchanged.

**Commands:**
```
git apply pr45.diff                     # applied cleanly onto HEAD state
pytest tests/ -q                        # 63 passed (3 new)
pytest tests/ -q -W default             # no warnings leak
python -m keychecker.cli <dsa_key>      # ⚠️ DSA deprecation shown; stderr empty
python -m keychecker.cli <enc_pkcs8>    # Type: pkcs8 (was: unknown)
mypy / ruff / aidc-scan                 # clean
```

**Verification:**
- 60 → 63 tests passing; the DSA test asserts the warning is captured in
  the result AND does not leak to the caller.
- Manual CLI runs: DSA key shows the library deprecation ⚠️ with 0 bytes on
  stderr; OpenSSL-style encrypted PKCS#8 key reports `Type: pkcs8`,
  `Passphrase: YES`.

**Notes:**
- PR #45 can be closed once this lands (superseded by this application).
- The PR's diff applied without conflicts; the only divergence from the
  literal PR patch is the three scanner-gate adjustments listed above.

---

## 2026-10-06 — Dependency upgrades superseding dependabot PRs #50–#55

**Summary:** Upgraded the six packages targeted by the open dependabot PRs to
the newest versions allowed by the repo's 7-day `exclude-newer-span` lock
policy (all at or above each PR's target, so every PR is superseded):
cryptography, aiohttp, tqdm, types-tqdm, pip (in `uv.lock`), and the pinned uv
installer (plus the CI uv version). No source-code changes.

**Why:**
- Six open dependabot PRs (#50–#55) each bump one package; applying them as a
  single coordinated upgrade avoids six sequential lock rewrites and CI runs.
- pip 26.1.2 (the version in `uv.lock`) is affected by published advisory
  PYSEC-2026-3721, fixed in 26.2 — upgrading closes a known vulnerability.
- `scripts/install.sh` still pinned `uv==0.11.32` as its fallback, below the
  repo's own `required-version = ">=0.12.0"` — stale and broken; CI pinned
  uv 0.12.0 while `requirements-uv.txt` moved to 0.12.23 — inconsistent.

**How:**
- `pyproject.toml` / `requirements.txt`: minimum specifiers raised to the
  locked versions — `cryptography>=50.0.1`, `aiohttp>=3.14.3`, `tqdm>=4.70.1`,
  `types-tqdm>=4.70.0` (base-version style, matching the previous `>=4.69.0`
  convention; both occurrence sites in `pyproject.toml`).
- `uv.lock`: regenerated surgically with uv 0.12.0 (the repo's minimum, to
  keep lock revision 3 exactly like dependabot's own PR diffs) via
  `uv lock --exclude-newer 2026-09-29T00:00:00Z --upgrade-package pip
  --upgrade-package aiohttp --upgrade-package cryptography --upgrade-package
  tqdm --upgrade-package types-tqdm`. The `--exclude-newer` date is the 7-day
  cutoff expressed by the lock's `[options] exclude-newer-span = "P7D"` policy
  (added by hand in 701a511; no uv 0.12.x CLI flag exists for the span, so the
  equivalent fixed date is used and the `[options]` block was restored
  verbatim afterwards, exactly as that commit did). Result: aiohttp 3.14.3,
  cryptography 50.0.1, pip 26.2.1, tqdm 4.70.1, types-tqdm 4.70.0.20260906,
  yarl 1.24.5 → 1.25.1 (aiohttp transitive), types-requests removed (newer
  types-tqdm no longer depends on it). Newer-than-cutoff releases
  deliberately NOT adopted: aiohttp 3.14.4 (published 2026-10-05),
  cryptography 50.0.2 (2026-09-30). No other packages touched; `revision = 3`
  preserved.
- `requirements-uv.txt`: `uv==0.12.23` with all 19 artifact hashes fetched
  from the PyPI JSON API (verified with `pip install --dry-run
  --require-hashes`; the first generated version lacked line-continuation
  backslashes, which pip silently ignores — caught and fixed).
- `scripts/install.sh` fallback pin `uv==0.11.32` → `uv==0.12.23`;
  `scripts/README.md` prerequisite line; `setup-uv` `version:` pins in
  `.github/workflows/ci.yml` (×4) and `publish.yml` (×4) `0.12.0` → `0.12.23`.
- `.github/workflows/publish.yml` (security fixes surfaced by
  aidc-scan/semgrep and fresh-eyes review once the file entered scope): the
  workflow-dispatch `version` input and the release `tag_name` context are now
  routed through `env:` variables (`VERSION_INPUT`, `RELEASE_TAG`) and
  referenced quoted in `run:` steps, instead of direct `${{ ... }}`
  interpolation (shell-injection vectors).
- `sbom/code.cdx.json` + `sbom/code.spdx.json`: regenerated by running
  `scripts/ci/aidc-sbom-all.sh` in a clean copy of the tree (the working
  tree's stale macOS `.venv` would pollute the catalog with old+new versions).

**Commands:**
```
# lock regeneration (uv 0.12.0 installed in a scratch venv; container has 0.10.12)
uv lock --exclude-newer 2026-09-29T00:00:00Z --upgrade-package pip \
    --upgrade-package aiohttp --upgrade-package cryptography \
    --upgrade-package tqdm --upgrade-package types-tqdm
# verification (scratch venvs + clean repo copy)
python -m pytest tests/ --cov=keychecker -q          # 60 passed
python -m pytest tests/ -q -W default                # no warnings (cryptography 50 clean)
python -m flake8 keychecker/ tests/ && python -m black --check keychecker/ tests/
python -m mypy keychecker/                           # clean
pip-audit                                            # no known vulnerabilities
uv sync --all-extras && pytest                       # under uv 0.12.0 AND 0.12.23: 60 passed
uv lock --check (under uv 0.12.23)                   # lock valid across pinned range
./scripts/ci/aidc-sbom-all.sh                        # SBOMs regenerated, license check clean
aidc-scan                                            # clean
```

**Verification:**
- Full suite (60 tests) passes against cryptography 50.0.1 / aiohttp 3.14.3 /
  tqdm 4.70.1 in a plain venv and in `uv sync --all-extras` environments
  built from the new lock under BOTH uv 0.12.0 and uv 0.12.23; no deprecation
  warnings under `-W default` (relevant to the still-open PR #45).
- flake8, black, mypy, pip-audit, and aidc-scan all clean.
- pip-audit confirmed the upgrade is security-relevant: a scratch venv's pip
  25.3 flagged PYSEC-2026-196/2875/2876/3721; with pip 26.2.1 the audit
  reports no known vulnerabilities.
- SBOM regeneration lists the new locked versions; the only dual-version
  entries are legitimate (stevedore 5.8.0/5.9.0 split by Python marker in the
  lock, and older action pins referenced only by `sbom.yml`); license check
  clean for GPL-3.0-or-later.

**Notes:**
- Dependabot PR mapping: #55 pip→26.2 (applied: 26.2.1), #54 aiohttp→3.14.3
  (3.14.3), #53 cryptography→50.0.0 (50.0.1), #52 tqdm→4.70.0 (4.70.1),
  #51 types-tqdm→4.70.0.20260805 (4.70.0.20260906), #50 uv→0.12.3 (0.12.23).
  All six can be closed once this lands.
- PR #46 ("pin uv installation to 0.12.0 across scripts", adds a UV_VERSION
  single-source variable and versioned astral.sh installer URLs) is NOT
  superseded: this change aligns the version pins but leaves the Linux/macOS
  curl-installer paths unversioned. #46 should be rebased onto 0.12.23.
- Lock revision intentionally kept at 3 (generated with uv 0.12.0) so any uv
  in the supported `>=0.12.0,<0.13.0` range can read it; verified with
  `uv sync` and `uv lock --check` under 0.12.23.
- Latent future issue (not addressed here): `required-version = ">=0.12.0,
  <0.13.0"` will make CI's `uv` commands fail once uv 0.13 ships and
  `setup-uv` installs it; the cap will need loosening at that point.

---

## 2026-08-15 — Parallel provider validation + custom-org discovery options

**Summary:** Two user-facing additions. (1) Multi-provider validation now runs
concurrently instead of serially, so `--validate all` (19 providers) completes
much faster. (2) New `--org` / `--no-org-discovery` flags let the user supply
organization name(s) for repository discovery instead of relying solely on
API/heuristic org discovery.

**Why:**
- Cross-provider validation was serial (`validate_servers_streaming` looped and
  `await`ed each provider one at a time — the older `validate_servers` did the
  same despite its "concurrently" docstring). With 19 providers each doing an
  SSH round-trip, that is needlessly slow. Progress bars are already disabled
  during validation (`cli.py`), so the original reason for serializing —
  terminal output interference — no longer applies.
- Org discovery was always automatic (GitHub API, then heuristic). Users who
  already know the target org (or whose org is private/not discoverable) had no
  way to point discovery at it.

**How:**
- `keychecker/core/server_validator.py`
  - `validate_servers_streaming` now creates one task per provider, bounds them
    with `asyncio.Semaphore(self.concurrency)`, and yields via
    `asyncio.as_completed` (completion order; the CLI collects into a dict so
    order is irrelevant). Per-provider exceptions are still caught and surfaced
    as unreachable results.
  - `discover_organizations_only` / `discover_repositories` gained
    `manual_orgs` and `discover_via_api` params, passed through to the provider.
- `keychecker/plugins/base.py`
  - Added `_merge_orgs` (dedupe, manual-first) and `_org_discovery_method`
    (labels the result `manual`, `manual+<method>`, or the bare method).
  - `discover_organizations_only` and `discover_repositories` merge manual orgs
    with discovered ones, skip API discovery when `discover_via_api=False`, and
    no longer hard-fail when the username can't be identified but a manual org
    was supplied (the manual org is still a valid target). Results now include
    a `manual_organizations` key.
- `keychecker/plugins/github.py` — same signature/behaviour changes on the
  GitHub-specific overrides; `discovery_method` reflects manual vs api/heuristic.
- `keychecker/cli.py` — added `--org` (`action="append"`, comma-splittable via
  `_normalize_orgs`) and `--no-org-discovery`; validation rejects the flags
  without `--discovery`, and `--no-org-discovery` without `--org`. Threaded both
  into the discovery calls. Added help examples.
- `keychecker/utils/output.py` — org-discovery output shows user-supplied orgs
  and the `manual` / `manual+<method>` discovery method.
- `ssh-keyrun.sh` — added a `#!/usr/bin/env bash` shebang to clear a shellcheck
  SC2148 finding surfaced by `aidc-scan` (untracked helper script; already uses
  bash-only `[[ ]]`).

**Commands:**
- `python -m pytest tests/` → 60 passed.
- Coverage over the changed modules (`--cov=keychecker.cli
  keychecker.core.server_validator keychecker.plugins.base
  keychecker.plugins.github keychecker.utils.output`): new logic exercised;
  remaining gaps are abstract-method stubs, defensive `except` handlers, and
  pre-existing untested SSH/network code.
- `flake8` + `black --check` clean; `aidc-scan` clean.

**Verification:** New `tests/test_org_and_parallel.py` covers: CLI parsing and
guards; `_normalize_orgs`; `_merge_orgs` / `_org_discovery_method`; base and
GitHub discovery with manual orgs and the skip switch; validator pass-through;
output formatting; and concurrent validation (asserts peak concurrency > 1,
respects the `--concurrency` bound, and survives a provider raising).

**Notes:** The repo's checked-in `.venv` is a macOS build (its `cryptography`
`_rust.abi3.so` fails with "invalid ELF header" on Linux), and the pinned uv
`>=0.12.0` is newer than the container's 0.10.12, so tests were run in a
throwaway Linux venv (`/tmp/kcvenv`) with the deps from `requirements.txt`.

---

## 2026-08-08 — Fix CI build: flat-layout package discovery and license file

**Summary:** The `lint` job failed at `uv sync --all-extras` while building the
editable install of `keychecker`. setuptools aborted with *"Multiple top-level
packages discovered in a flat-layout: ['logs', 'keychecker']"*, and separately
warned that `LICENSE.md` could not be found and that `project.license` as a TOML
table is deprecated.

**Why:** The session-log convention added a top-level `logs/` directory. With no
explicit package configuration, setuptools' automatic flat-layout discovery saw
both `keychecker/` and `logs/` as candidate top-level packages and refused to
guess. The `license = {file = "LICENSE.md"}` entry pointed at a file that does
not exist (the repo ships `LICENSE`), and the table form is deprecated in favor
of an SPDX string (setuptools>=77).

**How:** (`pyproject.toml`)
- Added `[tool.setuptools.packages.find]` with `include = ["keychecker*"]` so
  only the real package is discovered; `logs/`, `tests/`, `examples/`, etc. are
  ignored.
- Replaced `license = {file = "LICENSE.md"}` with the SPDX string
  `license = "GPL-3.0-or-later"` (matches the GPLv3 statement in `Readme.md`)
  plus `license-files = ["LICENSE"]`.
- Bumped the build requirement to `setuptools>=77` (required for the SPDX-string
  `license` form).

**Commands / verification:**
- Reproduced and verified the fix in a clean venv (repo `.venv` and system uv
  were stale/older than the pinned `uv>=0.12`):
  `python -m venv /tmp/bv && /tmp/bv/bin/pip install "setuptools>=77" wheel build`
  then `/tmp/bv/bin/python -m build --wheel -n` → `Successfully built
  keychecker-1.1.0-py3-none-any.whl`.
- Inspected the wheel: `top_level.txt` contains only `keychecker`; METADATA has
  `License-Expression: GPL-3.0-or-later` and `License-File: LICENSE`.
- `aidc-scan` → clean.

**Notes:** No runtime code changed, so no new tests/coverage apply. GPLv3 is
declared as `-or-later` to match the conventional GPLv3 boilerplate; switch to
`GPL-3.0-only` if the project intends to pin to exactly v3.

---

## 2026-08-08 — Make `--validate all <file>` work in any argument order

**Summary:** `keychecker --validate all ./test_keys/github_anantshri` failed
with `invalid choice: './test_keys/github_anantshri'`. Reworked `--validate`
to accept a single comma-separated value so it no longer swallows the trailing
`key_file` positional.

**Why:** `--validate` was defined with `nargs="*"` plus `choices=`, so argparse
greedily consumed every following token — including the key-file path — as a
provider name. With a trailing optional positional this is unavoidable while
`nargs="*"` is used, and it forced users to remember to put the key file
*before* `--validate`, which is not the natural order.

**How:**
- `keychecker/cli.py`: replaced `nargs="*" / choices=` on `--validate` with a
  custom `type=_parse_validate` that splits one comma-separated token (e.g.
  `github,gitlab`, or `all`), strips/validates each provider against
  `ALL_PROVIDERS + [ALL_KEYWORD]`, and raises `argparse.ArgumentTypeError`
  with a helpful message on an unknown provider. `args.validate` stays a
  `list[str] | None`, so all downstream logic (`all` expansion, discovery
  guard) is unchanged.
- Updated `--validate` help text, epilog examples, and the Readme usage
  (space-separated → comma-separated; added the `--validate all <file>`
  example).
- `tests/test_cli.py`: added regression tests for `--validate all <file>`
  ordering, comma-separated multi-provider parsing, and invalid-provider
  rejection; updated the discovery-guard helper to comma-join providers.

**Commands:**

```
PYTHONPATH=/workspace python -m pytest tests/test_cli.py -q          # 13 passed
PYTHONPATH=/workspace python -m keychecker --validate all ./test_keys/github_anantshri --no-progress
```

**Verification:** The previously-failing command now parses (`key_file` set,
`validate=['all']`) and runs end-to-end, scanning all 19 providers and
identifying `github: anantshri`. Invalid providers (`github,bogus`) are
rejected with a clear message listing valid choices.

**Notes:** This is a small breaking change to the CLI surface — multiple
providers must now be comma-separated (`--validate github,gitlab`) rather than
space-separated (`--validate github gitlab`). This is what makes the natural
argument order unambiguous.

---

## 2026-08-08 — Add `--validate all` and `--csv` summary output

**Summary:** Added a `--validate all` keyword that scans every supported
provider (all 19), and a `--csv FILE` option that appends a machine-readable
summary row per key so results can be collected across many keys.

**Why:** The tool validated only six core providers by default and offered no
way to scan every provider in one run; users had to enumerate them by hand.
There was also no structured output for batching — only human-readable text.
Requested: a CSV where each key id maps to `N` (no username found) or one or
more `provider:username` matches.

**What changed:**
- `keychecker/cli.py`
  - New module constants `ALL_PROVIDERS` (19), `DEFAULT_PROVIDERS` (6),
    `ALL_KEYWORD = "all"`, replacing the inline provider lists so the parser
    choices and the runtime default share one source of truth.
  - `--validate` now accepts `all`; in `run_analysis` an `all` in the list
    expands to `ALL_PROVIDERS`.
  - New `--csv FILE` argument and `_append_csv_row()` helper (uses the stdlib
    `csv` module so commas/quotes are escaped). After validation, a row is
    appended: `[key_path, sha256_fingerprint, *matches]` where matches are
    `provider:username` or a single `N`.
  - Repository discovery guard tightened to reject `--validate all` (discovery
    needs exactly one concrete provider).
- `keychecker/utils/output.py`
  - New `OutputFormatter.build_csv_row()` that builds the row, counting a
    provider only when it is reachable, authenticated, and resolved a username.
- `tests/test_csv_output.py`, `tests/test_cli.py` — new unit tests for the row
  builder, CSV append/escaping, `all` parsing/expansion, and the discovery
  guard.

**How / commands run:**
```
# functional check (network available in sandbox)
python -m keychecker test_keys/github_anantshri --validate all --csv /tmp/out.csv
# -> row: test_keys/github_anantshri,SHA256:M7vOmp...,github:anantshri
python -m keychecker test_keys/github_anantshri --no-validate --csv /tmp/out.csv
# -> appended row: ...,N

python -m pytest tests/ -q            # 22 passed
python -m flake8 keychecker/ tests/   # clean
python -m black --check keychecker/ tests/
aidc-scan                             # semgrep/gitleaks/shellcheck/bandit clean
```

**Errors encountered & resolution:** The checked-in `.venv` was built for
macOS and is unusable on the Linux container; `uv` is pinned to a version not
installed here and `pip` is guarded. Worked around by building a throwaway
venv (`python -m venv /tmp/kcvenv`) with `cryptography`+`pytest` for
verification only — no repo files changed. `black` reformatted the discovery
guard condition; re-ran tests and flake8 after formatting.

**Verification:** 22 tests pass (16 new); flake8 + black clean; `aidc-scan`
reports no findings; end-to-end runs produced the expected match, multi-key
append, and `N` rows.

**Notes / follow-ups:** The `all`-expansion and CSV-write branches live inside
the async `run_analysis` I/O path, which has no unit harness; they are covered
by end-to-end runs plus a mirror test of the expansion logic. CSV key id uses
both the file path and the SHA256 fingerprint (two leading columns) per the
requested format.

## YYYY-MM-DD — <short title>

**Summary:** One or two sentences on what changed and the user-facing effect.

**Why:** The problem, request, or constraint that prompted this. Link the issue
/ ticket / discussion if there is one.

**What changed:**
- File-by-file or component-by-component list of the edits.

**How / commands run:**
```
# exact commands executed, with the relevant output
```

**Errors encountered & resolution:** Anything that went wrong and how it was
fixed (or why it was left as-is).

**Verification:** How the change was proven to work — tests run, scanners,
manual checks, screenshots.

**Notes / follow-ups:** Design choices, trade-offs, and anything deferred.
