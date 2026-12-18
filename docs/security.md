# Security Notes

How KeyChecker handles sensitive data, what tradeoffs it makes, and the
supply-chain security automation that guards this repository.

## Threat model & authorized use

KeyChecker is **offensive-security research tooling**: given an SSH private
key, it fingerprints the key and checks which Git hosting accounts it
unlocks. Only use it against keys and accounts **you own or are explicitly
authorized to test**. Some providers log SSH handshakes — validation
attempts are visible to the remote side.

## Private key handling

- Keys are **read in-memory only** (`keychecker/core/key_analyzer.py`);
  key contents are never uploaded, written to disk, or included in any
  output (human, CSV, or JSON).
- Server validation and repository discovery pass only the **key path** to
  the local `ssh` / `git` clients. The key material never leaves your
  machine beyond what SSH authentication itself transmits.
- Passphrase-protected keys are analyzed structurally; the tool never asks
  for or stores a passphrase, and it says so explicitly when validation is
  not possible without decrypting the key.
- No temporary files are created by the main tool. (`examples/demo.py`
  writes its demo key to a 0600 temp file and deletes it in a `finally`
  block.)

## Host-key verification tradeoff (intentional)

All SSH invocations set:

```
-o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null
```

This is a **deliberate tradeoff** for a scanning tool: keys being tested are
often run against many hosts from clean environments, and pinning host keys
would require per-host known-hosts management the tool does not have.

**Consequence:** validation connections are vulnerable to man-in-the-middle
attacks. An attacker positioned between you and the provider can impersonate
the provider and observe the handshake. What they learn is limited to what
an SSH public-key handshake reveals (your public key material and the
attempt itself) — the private key is never exposed — but treat validation
results against untrusted network paths with suspicion. Run validation from
a trusted network when possible.

## Data in outputs

- Raw server **banners** are stored in every validation result and appear in
  verbose output and `--json` documents. Banners can contain provider-side
  account hints; that is the tool's purpose.
- The `--github-token` value (from `--github-token` or `GITHUB_TOKEN`) is
  sent only as an `Authorization` header to api.github.com and is never
  logged or written to outputs. GitHub Enterprise targets force-clear the
  token so github.com credentials are never sent to self-hosted hosts.
- The GitHub commit-signing key check queries the public
  `GET /users/{username}/ssh_signing_keys` endpoint (or `GET /user` with a
  token to resolve the token owner). Only the username is sent; the public
  key derived from the private key is compared locally and never
  transmitted. The check is fail-soft — API errors never change the exit
  code.

## Supply-chain security automation

This repository runs the following checks (see `.github/workflows/`):

| Check | Where | What it does |
|-------|-------|--------------|
| semgrep + gitleaks + language scanners | `aidc-scan` (pre-completion gate) | SAST + secret scanning scoped to changed files |
| bandit + pip-audit | `ci.yml` | Python SAST + dependency vulnerabilities |
| osv-scanner | `osv-scanner.yml` (weekly cron + PRs) | Dependency vulnerability DB sweep |
| Dependabot | `dependabot.yml` (daily) | Dependency bumps (uv ecosystem) |
| syft + grype (checksum-pinned) | `sbom.yml` | SBOM generation + vulnerability scan |
| OSSF Scorecard | `scorecard.yml` (weekly cron) | Supply-chain platform posture |

Actions are SHA-pinned and workflows use least-privilege default
permissions (`permissions: {}`; the sbom workflow grants `contents: read`).

## SBOM / license pipeline contract

`scripts/ci/aidc-sbom-all.sh` is a thin entry point any CI can call — all
configuration is **env-in**, results are **exit-code-out**:

- `AIDC_LICENSE_MODE` — `warn` (default; dev loop) or `fail` (CI gate)
- `AIDC_IMAGE_REF` — when set, also produces a build-time SBOM and a
  code-vs-build diff; unset means code-level SBOM only
- `AIDC_SBOM_DIR` — output directory (default `./sbom`)
- `AIDC_LICENSE_SBOM` — SPDX document reused for the license check
  (defaults to the just-generated code SBOM)

Exit codes: `0` ok · `1` license conflict (fail mode) · `2` missing tool /
usage error.

**Repository policy:** generated SBOMs are **not committed** (`sbom/` is
gitignored). They are produced by the `sbom.yml` workflow on every push/PR
and uploaded as workflow artifacts, so any release can be audited without
carrying ~1.2 MB of regenerable JSON in git history.

## Reporting vulnerabilities

Please report security issues privately via
[keychecker@cyfinoid.com](mailto:keychecker@cyfinoid.com) rather than a
public GitHub issue.
