# 🔑 KeyChecker

_A fast CLI tool to fingerprint SSH private keys and identify which Git hosting accounts they unlock (GitHub, GitLab, Bitbucket, Codeberg, Gitea, Hugging Face)._

> 🔬 **Part of Cyfinoid Research's Software Supply Chain Security Research**  
> This tool is created by [Cyfinoid Research](https://cyfinoid.com/research/software-supply-chain-security/) as part of our offensive tooling research focused on identification of next steps once an SSH private key is discovered. Learn more about our software supply chain security research and training programs.

---

## 📦 Latest Release: v1.8.0 (2026-12-04)

**Current version:** `1.8.0` — requires Python 3.11+ (tested on 3.11–3.13). Full history: [CHANGELOG.md](CHANGELOG.md).

What's new in v1.8.0:

- 🗂 **Batch mode** — point at a directory: every key file analyzed and
  validated in one run, with a combined `--json` report (`"batch": true`,
  per-key `results` array, exit-code summary) and one CSV row per key
- 🔐 **New key formats** — FIDO2/hardware-backed (`sk-`) keys analyzed
  structurally (no token required) and PuTTY PPK v2/v3 files analyzed
  with an explicit validation-skip note
- 🌍 **Custom-server upgrades** — banner-based server-type auto-detection
  for bare `--server HOST`, Bitbucket Data Center and Azure DevOps Server
  types, and `--use-ssh-config` (host aliases, ProxyJump/ProxyCommand)
- 🔎 **Smarter repository discovery** — public-repository filtering
  (opt back in with `--include-public`), `--smart-wordlist` candidate
  generation, a bundled default wordlist, and GitHub rate-limit
  wait-and-retry with honest JSON reporting
- 🏢 **Honest organization discovery** — every provider reports its
  capability in `--json`; token-gated APIs for Gitea.com, Codeberg and
  Gitee (`--gitea-token` / `--codeberg-token` / `--gitee-token`)
- 🤖 **Engineering** — 3-OS (Linux/macOS/Windows) × Python 3.11–3.13 CI
  matrix with weekly scheduled runs, pre-commit hooks (ruff), mypy over
  tests, and branch coverage measured at 80% (enforced via a
  `fail_under` ratchet)

---

## ✨ Features

### 🔍 Key Intelligence
- **Multi-format support**: OpenSSH, PEM, DER, PuTTY PPK (v2/v3) and
  FIDO2/hardware-backed (`sk`) private key formats
- **Key type detection**: `ed25519`, `rsa`, `ecdsa`, `dsa`, `ed25519-sk`,
  `ecdsa-sk` with security analysis (FIDO2 keys flagged as hardware-backed;
  analyzed structurally — no token required)
- **Batch mode**: point at a directory — every key file is analyzed and
  validated in one run with a combined JSON report and per-key exit codes
- **Security validation**: Flags deprecated/insecure algorithms and weak key sizes
- **Passphrase detection**: Identifies if private keys are encrypted
- **Metadata extraction**: Public key, fingerprints (SHA256/MD5), and comments
- **Insight parsing**: Extracts local username, hostname, and IP addresses from comments

### 🌐 Account Discovery
- **Multi-provider support**: GitHub, GitLab, Bitbucket, Codeberg, Gitea, Hugging Face
- **Safe SSH handshakes**: Read-only validation without triggering repo operations
- **Username extraction**: Parses SSH identity banners to recover mapped usernames
- **Organization discovery**: Identifies user membership in organizations (GitHub API),
  or target a known org directly with `--org` / `--no-org-discovery`
- **GitHub commit-signing key check**: When GitHub is validated, checks
  whether the key is registered as an SSH **signing key** (used for signed
  commits/tags — a separate list from authentication keys) via GitHub's
  public `/users/{username}/ssh_signing_keys` endpoint
- **Parallel validation**: `--validate all` and multi-provider checks run
  concurrently (bounded by `--concurrency`)

### 📁 Repository Discovery
- **Private repo detection**: Uses `git ls-remote` probes with wordlists
- **Concurrent scanning**: Configurable parallel connections for speed
- **Progress tracking**: Real-time progress bars during discovery
- **API integration**: GitHub token support for enhanced organization discovery

### 📊 Output Modes
- **Human-readable tables**: Clean, formatted output by default
- **CSV summary**: `--csv FILE` appends one machine-readable row per key
- **JSON summary**: `--json FILE` writes a full machine-readable JSON report
- **Exit codes**: Automation-friendly return codes
- **Verbose logging**: Debug and trace information
- **Public key export**: Save derived public keys to files

---

## 🚀 Quick Start

### Installation

> **Requirements:** Python 3.11+ (3.11–3.13 tested in CI).

```bash
# Using pipx (recommended for end users)
pipx install keychecker

# Using uv (recommended for developers)
uv add keychecker

# Using pip (legacy)
pip install --user keychecker

# From source (development)
git clone https://github.com/cyfinoid/keychecker
cd keychecker
./scripts/install.sh           # Install uv with pinned version & hashes
./scripts/setup-dev.sh         # Set up development environment
```

### Basic Usage

```bash
# Analyze a private key and Validate against servers (default behavior)
keychecker ~/.ssh/id_ed25519

# Validate against specific servers only (comma-separated, no spaces)
keychecker ~/.ssh/id_ed25519 --validate github,gitlab,bitbucket,codeberg,gitea,huggingface

# Validate against specific servers only
keychecker ~/.ssh/id_rsa --validate github,gitlab,huggingface

# Validate against every supported provider (all 19) — order doesn't matter
keychecker ~/.ssh/id_ed25519 --validate all
keychecker --validate all ~/.ssh/id_ed25519

# Append a CSV summary row (key path, fingerprint, provider:username / N)
keychecker ~/.ssh/id_ed25519 --validate all --csv results.csv

# Skip server validation (local analysis only)
keychecker ~/.ssh/id_ed25519 --no-validate
```

The `--csv` file grows by one row per run, so it composes with a shell loop to
scan a directory of keys into a single sheet:

```bash
for key in ~/keys/*; do
  keychecker "$key" --validate all --csv results.csv --no-banner --no-progress
done
# results.csv:
#   ~/keys/id_ed25519,SHA256:M7vOmp...,github:anantshri,gitlab:anant
#   ~/keys/id_rsa,SHA256:DE8Kf...,N
```

Note: custom server names may contain colons (e.g.
`gitlab-git.corp.example.com:2222:alice`), so CSV consumers should split
`provider:username` entries on the **last** colon.

### Repository Discovery

```bash
# Discover private repositories on GitHub
keychecker ~/.ssh/id_rsa --validate github --discovery repo_names.txt

# No wordlist file? A bundled default wordlist is used with --smart-wordlist,
# plus candidates generated from the discovered username/organizations:
keychecker ~/.ssh/id_rsa --validate github --smart-wordlist
# (acme → acme-backup, acme-docs, acme-internal, … — merged and deduplicated)

# Discover private repositories on Hugging Face
keychecker ~/.ssh/id_rsa --validate huggingface --discovery repo_names.txt

# With GitHub API token for enhanced organization discovery
export GITHUB_TOKEN=ghp_your_token_here
keychecker ~/.ssh/id_rsa --validate github --discovery repo_names.txt

# Or pass token directly
keychecker ~/.ssh/id_rsa --validate github --discovery repo_names.txt --github-token ghp_your_token_here

# Target a known org (merged with auto-discovered orgs)
keychecker ~/.ssh/id_rsa --validate github --discovery repo_names.txt --org acme

# Only test the given org(s); skip automatic org discovery
keychecker ~/.ssh/id_rsa --validate github --discovery repo_names.txt --org acme --no-org-discovery
```

---

## 🗂 Batch Mode & Additional Key Formats

### Batch Mode (directory input)

```bash
# Analyze + validate every key file in a directory (one combined report)
keychecker ~/keys/ --no-validate --json batch-report.json

# With CSV (one row per key) — per-key errors are isolated, not fatal
keychecker ~/keys/ --validate github --csv results.csv
```

Batch mode skips dotfiles and `*.pub` files. The combined JSON document
carries `"batch": true`, a per-key `results` array and a `summary` with
exit-code counts. Exit-code aggregation: the highest-severity per-key code
wins (4 > 3 > 2 > 1 > 0) — a batch exits 0 only when every key does.

### FIDO2 / Hardware Keys

`sk-` keys (`ed25519-sk`, `ecdsa-sk`) are analyzed structurally — no
hardware token required — and server validation runs normally (`ssh`
handles them natively). Security output marks them `hardware_backed`.

### PuTTY PPK Keys

PPK v2/v3 files are analyzed (type, fingerprints, public key, encryption,
comment). Server validation is skipped with an explicit note — `ssh`
requires OpenSSH/PEM keys; convert with `puttygen -O private-openssh`.

## 📖 Usage Reference

### Command Line Options

```bash
keychecker INPUT [OPTIONS]

Positional Arguments:
  INPUT                 Path to private key file

Options:
  -i, --input PATH      Path to private key file (alternative to positional)
  
  --validate PROVIDERS  Comma-separated server(s) to validate against, e.g.
                        "github" or "github,gitlab" (default: the six core
                        providers). Use "all" for every provider.
                        Choices: github, gitlab, bitbucket, codeberg, gitea,
                        huggingface, dataops, assembla, boltic, sourcehut,
                        notabug, azuredevops, framagit, gitverse, launchpad,
                        gitee, coding, codeup, gitflic, all
  --no-validate         Skip server validation (local analysis only)
  
  --discovery FILE      Enable repository discovery with wordlist file
                        (requires exactly one concrete --validate server;
                        when omitted together with --smart-wordlist, a
                        bundled default wordlist is used)
  --smart-wordlist      Augment the repository wordlist with candidates
                        generated from the discovered
                        username/organizations (e.g. acme → acme-backup,
                        acme-docs, …); without --discovery, the bundled
                        default wordlist is the base
  --org ORG             Custom organization name to target during repository
                        discovery, merged with API-discovered orgs. Repeatable
                        and comma-separated (e.g. --org acme --org foo,bar).
                        Requires --discovery (or --smart-wordlist).
  --no-org-discovery    Skip automatic org discovery; test only the org(s)
                        given with --org (requires --org)
  --include-public      Keep publicly-readable repositories in the results
                        (default: skipped via an anonymous HTTPS probe on
                        providers with a known HTTPS layout)
  
  --server TARGET       Custom server target, format [TYPE@]HOSTNAME[:PORT]
                        (TYPE: gitlab, gitea, github, generic, bitbucket,
                        azuredevops — TYPE omitted = auto-detect from the
                        SSH banner). Repeatable and comma-separated
  --servers-file FILE   File with custom server targets, one per line
                        (# comments and blank lines ignored); merged with
                        --server targets
  --ssh-user NAME       SSH login username for custom server targets
                        (default: git); requires --server/--servers-file
  --use-ssh-config      Honor ~/.ssh/config for custom --server/
                        --servers-file targets (host aliases,
                        ProxyJump/ProxyCommand, per-host users)
  
  --github-token TOKEN  GitHub API token for enhanced organization discovery
  --github-user USERNAME GitHub username to check for a commit-signing key
                        match (needed when the key is signing-only and
                        cannot authenticate over SSH; requires GitHub
                        validation)
  --no-progress         Disable progress bars during repository discovery
  
  --public-out FILE     Save derived public key to file
  --csv FILE            Append a CSV summary row for the key: key path,
                        SHA256 fingerprint, then one "provider:username" per
                        identified account, or a single "N" if none found
  --json FILE           Write a machine-readable JSON summary to FILE
                        ("-" for stdout). With "-", stdout contains only
                        JSON. Includes key analysis, validation, and
                        organization/repository discovery results. Written
                        only when the key parses successfully. The document
                        carries a "schema_version" (currently 1) — key
                        automation off it rather than the tool version.
  --gitea-token TOKEN   Gitea.com API token for organization discovery
                        (required — the endpoint returns 401 without it;
                        or set GITEA_TOKEN)
  --codeberg-token TKN  Codeberg API token for organization discovery
                        (required — same 401 behavior; or set CODEBERG_TOKEN)
  --gitee-token TOKEN   Gitee API token for organization discovery
                        (required; or set GITEE_TOKEN)
  --no-banner           Suppress banner output
  
  --timeout SECONDS     Per-connection timeout (default: 5)
  --concurrency N       Max parallel connections; also bounds concurrent
                        multi-provider validation (default: 10)
  
  -v, --verbose         Enable debug/trace logs
  -V, --version         Show version number and exit
  -h, --help            Show help message
```

### Examples

```bash
# Basic key analysis
keychecker ~/.ssh/id_ed25519

# Validate against GitHub only
keychecker ~/.ssh/id_rsa --validate github

# Check whether a signing-only key is registered as a GitHub commit-signing key
keychecker ~/.ssh/id_ed25519 --validate github --github-user alice

# Same check using a token (resolves the token owner via GET /user)
keychecker ~/.ssh/id_ed25519 --validate github --github-token ghp_your_token_here

# Validate against Hugging Face only
keychecker ~/.ssh/id_rsa --validate huggingface

# Validate against every supported provider and record a CSV row
keychecker ~/.ssh/id_rsa --validate all --csv results.csv

# Write a JSON report for automation (key, validation, discovery results)
keychecker ~/.ssh/id_rsa --validate all --json report.json

# Emit pure JSON on stdout for piping into other tools
keychecker ~/.ssh/id_rsa --no-validate --json - | jq '.public_key.fingerprint_sha256'

# Check a key against self-hosted servers (banner parsing per type)
keychecker ~/.ssh/id_ed25519 --server gitlab@git.corp.example.com:2222
keychecker ~/.ssh/id_ed25519 --servers-file servers.txt --ssh-user code

# Discover repositories with custom wordlist
keychecker ~/.ssh/id_rsa --validate github --discovery my_repos.txt

# Discover repositories on Hugging Face
keychecker ~/.ssh/id_rsa --validate huggingface --discovery my_repos.txt

# Save public key to file
keychecker ~/.ssh/id_ed25519 --public-out my_key.pub

# Verbose output with custom timeout
keychecker ~/.ssh/id_rsa --validate github --timeout 10 --verbose

# Check version
keychecker --version
```

---

## 🌍 Supported Servers

| Server | Host | Features | Notes |
|--------|------|----------|-------|
| **GitHub** | `git@github.com` | Username extraction, Organization discovery, Commit-signing key check | SaaS platform |
| **GitLab** | `git@gitlab.com` | Username extraction | SaaS and Selfhostable platform |
| **Bitbucket** | `git@bitbucket.org` | Key confirmation | SaaS Platform |
| **Codeberg** | `git@codeberg.org` | Username extraction | SaaS based on forgejo |
| **Gitea** | `git@gitea.com` | Username extraction | Saas based on Gitea |
| **Hugging Face** | `git@hf.co` | Username extraction | AI/ML model hosting platform |
| **DataOps.live** | `git@app.dataops.live` | Key confirmation | Data engineering platform |
| **Assembla** | `git@git.assembla.com` | Username extraction | Source code & collaboration platform |
| **Boltic** | `git@ssh.git.boltic.io` | Key confirmation | Serverless platform (Fynd Boltic) |
| **SourceHut** | `git@git.sr.ht` | Username extraction | Open source forge |
| **NotABug** | `git@notabug.org` | Username extraction | Gitea-based free code hosting |
| **Azure DevOps** | `git@ssh.dev.azure.com` | Key confirmation | Microsoft DevOps platform |
| **Framagit** | `git@framagit.org` | Username extraction | GitLab-based forge by Framasoft |
| **GitVerse** | `git@gitverse.ru` | Key confirmation | Russian Git platform by SberTech |
| **Launchpad** | `git@git.launchpad.net` | Key confirmation | Canonical/Ubuntu code hosting |
| **Gitee** 🇨🇳 | `git@gitee.com` | Username extraction | Chinese Git platform (OSCHINA) |
| **CODING.net** 🇨🇳 | `git@e.coding.net` | Key confirmation | Chinese DevOps platform (Tencent) |
| **CodeUP** 🇨🇳 | `git@codeup.aliyun.com` | Username extraction | Chinese DevOps Git (Alibaba Cloud) |
| **GitFlic** 🇷🇺 | `git@gitflic.ru` | Key confirmation | Russian Git hosting platform |

### Organization Discovery

Organization discovery support varies by provider (reported honestly in
`--json` as `org_discovery_capability` + `org_discovery_note` instead of a
silent empty list):

| Capability | Providers | Behavior |
|------------|-----------|----------|
| `api` | GitHub | Public API, works without a token (`--github-token` raises rate limits) |
| `heuristic` | Hugging Face | Probe-based candidate guessing |
| `token-required` | Gitea.com, Codeberg, Gitee | API endpoints return **401 without a token** (verified 2026-12-03) — pass `--gitea-token` / `--codeberg-token` / `--gitee-token` (or the `GITEA_TOKEN` / `CODEBERG_TOKEN` / `GITEE_TOKEN` env vars) |
| `none` | GitLab, Bitbucket, Azure DevOps, SourceHut, Launchpad, and others | Not available; manual `--org` targeting still works for repository discovery |

Manual `--org` targeting works for every provider regardless of capability.

### GitHub Commit-Signing Key Check

GitHub stores SSH keys in two independent lists: **authentication keys**
(used for git over SSH) and **signing keys** (used to sign commits and
tags). A key found on a developer's machine may be registered only as a
signing key — it fails SSH authentication, yet can still forge signed
commits. When GitHub is among the validated providers, KeyChecker queries
the public `GET /users/{username}/ssh_signing_keys` endpoint and compares
the key blob locally (the public key is never sent to GitHub).

The username comes from, in order:

1. the SSH validation banner (key authenticates as an authentication key),
2. `--github-user USERNAME` (for signing-only keys, which fail SSH auth),
3. `GET /user` when `--github-token` / `GITHUB_TOKEN` is configured.

Without a username or token the check reports `not checked` with guidance
rather than guessing. Results appear under `GitHub Commit Signing:` in
human output and as the top-level `github_signing_key` object in `--json`
(`checked`, `is_signing_key`, `username`, `matches` with `id`/`title`/
`created_at`, `source`, `error`). GitHub Enterprise targets are not
supported (reported as `not checked`). The check is fail-soft: API rate
limits, 404s, or network errors never change the exit code.

### Custom / Self-Hosted Servers

Any SSH-reachable Git server can be checked with `--server` (repeatable,
comma-separated) or `--servers-file` (one target per line, `#` comments and
blank lines ignored). Target format: `[TYPE@]HOSTNAME[:PORT]` where TYPE
selects the banner parser — `gitlab`, `gitea`, `github` (GitHub Enterprise),
`bitbucket` (Bitbucket Data Center), `azuredevops` (Azure DevOps Server) or
`generic` (works with any SSH git server). When TYPE is omitted the server
type is **auto-detected** from the SSH banner (one probe connection;
unreachable hosts fall back to `generic`).

```bash
# Single custom server
keychecker ~/.ssh/id_ed25519 --server gitlab@git.corp.example.com:2222

# TYPE omitted — auto-detected from the SSH banner
keychecker ~/.ssh/id_ed25519 --server git.corp.example.com

# Several servers, with a non-default SSH login user
keychecker ~/.ssh/id_ed25519 --server gitea@git.dev.example.net \
  --server generic@git.legacy.example.org:2200 --ssh-user code

# Server list from a file
keychecker ~/.ssh/id_ed25519 --servers-file servers.txt

# Honor ~/.ssh/config (host aliases, ProxyJump/ProxyCommand)
keychecker ~/.ssh/id_ed25519 --server bitbucket@git.internal.corp --use-ssh-config
```

```text
# servers.txt — one [TYPE@]HOST[:PORT] per line
gitlab@git.corp.example.com:2222
gitea@git.dev.example.net
# generic@git.legacy.example.org   # disabled until DNS is fixed
```

#### Cloud platform notes (PLAN 6.5)

- **Google Cloud Source Repositories**: officially **End of Sale** (Google's
  migration docs, verified 2026-12-03) — no built-in provider; migrate to a
  supported forge.
- **AWS CodeCommit**: closure status could not be verified against official
  pages in this environment; no built-in provider. Existing customers can
  still check keys via a custom target (its SSH login user is the IAM SSH
  key ID, not `git`):
  `keychecker KEY --server generic@git-codecommit.us-east-1.amazonaws.com --ssh-user <IAM-SSH-KEY-ID>`

Notes:
- Custom targets are validated in addition to any `--validate` providers;
  using `--server` alone skips the default six providers.
- `--ssh-user NAME` sets the SSH login user for custom targets only
  (for deployments that changed it from the default `git`); built-in
  providers always use their own login user.
- API-based organization discovery is not available for custom targets —
  pass `--org` explicitly for repository discovery (discovery requires
  exactly one target overall).
- Results are keyed by display name (`TYPE-HOSTNAME[:PORT]`, e.g.
  `gitlab-git.corp.example.com:2222`) in all outputs, including CSV and
  `--json`.

---

## 📋 Example Output

### Key Analysis
```
🔑 KeyChecker - SSH Key Analysis Tool
=====================================

Key: ~/.ssh/id_ed25519
Type: ed25519
Bits: 256
Passphrase: NO
Public: ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAI... comment='user@hostname'
Comment: user@hostname
SHA256: SHA256:abc123...
MD5: MD5:12:34:56:78:9a:bc:de:f0

Insights: local_user=user, host=hostname
```

### Server Validation
```
Validation:
- github: username=john_doe ✅
- gitlab: username=jane_smith ✅
- bitbucket: authenticated ✅
- huggingface: username=anantshri ✅
```

### Repository Discovery
```
Organization Discovery:
- Personal repositories: john_doe
- Organizations: acme-corp, open-source-proj

Repository Discovery:
Found 3 accessible repositories:
- john_doe/secret-project (private)
- acme-corp/internal-tools (private)
- acme-corp/api-service (private)
```

---

## 🔐 Security Notes

- **Read-only operations**: No repository write operations performed
- **Local processing**: Private keys are processed in-memory, never uploaded
- **Authorized use only**: Only use against keys you own or are authorized to test
- **SSH handshake logging**: Some providers may log SSH connections - use responsibly
- **Host-key verification is disabled**: validation connections use
  `StrictHostKeyChecking=no` by design — a scanning tool cannot manage
  per-host `known_hosts`, which makes validation susceptible to
  man-in-the-middle attacks on untrusted networks. Full data-handling
  notes: [docs/security.md](docs/security.md).

---

## 🛠 Development

### Setup Development Environment

```bash
git clone https://github.com/cyfinoid/keychecker
cd keychecker

# Install uv (if not already installed)
./scripts/install.sh

# Set up development environment
./scripts/setup-dev.sh

# Run tests
./scripts/test.sh

# Run demo
uv run python examples/demo.py
```

### Project Structure

```
keychecker/
├── keychecker/
│   ├── core/           # Core analysis and validation logic
│   ├── plugins/        # Git hosting provider implementations
│   ├── utils/          # Output formatting and utilities
│   ├── cli.py          # Command-line interface
│   └── __main__.py     # Entry point
├── examples/           # Usage examples and sample data
├── tests/              # Test suite
└── docs/               # Documentation
```

### Adding New Providers

KeyChecker uses a plugin architecture for Git hosting providers. To add a new provider:

1. Create a new provider class in `keychecker/plugins/`
2. Inherit from `BaseGitProvider`
3. Implement required methods: `validate_key()`, `identify_user()`, `discover_organizations()`
4. Register the provider in `keychecker/plugins/__init__.py`

### Development Scripts

The project includes shell scripts to automate common tasks:

```bash
# Install uv (if needed)
./scripts/install.sh

# Set up development environment
./scripts/setup-dev.sh

# Run tests and quality checks
./scripts/test.sh

# Clean development environment
./scripts/clean.sh

# Build package for distribution
./scripts/build.sh

# Update version number (e.g. the next release after 1.8.0)
./scripts/version.sh 1.8.1
```

## Release Workflow

```bash
# Test publication workflow (recommended)
# 1. Use GitHub Actions to publish to TestPyPI:
#    - Go to Actions tab → "Publish to PyPI" → "Run workflow"
#    - Enter a test version (e.g., 1.8.1-rc1)
#    - This will test installation with pip, pipx, and uv (with --pre flag for pre-releases)
# 2. Create a GitHub release to publish to PyPI:
#    - Version consistency is automatically verified
#    - Production publication with full testing (stable versions only)
```
### Alternatives

```bash
# Manual publication (alternative)
export TESTPYPI_API_TOKEN=your_token
./scripts/publish-testpypi.sh

export PYPI_API_TOKEN=your_token
./scripts/publish-pypi.sh
```

See `scripts/README.md` for detailed script documentation.

---

## 📊 Exit Codes

| Code | Meaning |
|------|---------|
| `0` | Success |
| `1` | Runtime/IO/argument error |
| `2` | All servers unreachable |
| `3` | Repository discovery attempted, no repositories found |
| `4` | Key parsed but flagged (deprecated/insecure) |

Exit-code precedence: `4` (key-level security finding) wins over `2`/`3`
(run-outcome codes) — a flagged key is reported even when servers are
unreachable or discovery finds nothing.

---

## 🗺️ Roadmap

The eight-phase improvement plan tracked in [PLAN.md](PLAN.md) —
correctness fixes, provider tests, an architecture refactor, organization
discovery, discovery features, and key-format coverage (FIDO2/sk keys,
PuTTY PPK) — **shipped in full as v1.8.0** (2026-12-04); PLAN.md now
serves as the implementation record.

Status of the former roadmap list:

- ✅ **Self-hosted environments / arbitrary hosts** — shipped in v1.7.0
  (`--server` / `--servers-file` / `--ssh-user`)
- ✅ **Azure DevOps** — supported provider (self-hosted Azure DevOps
  Server targets since v1.8.0: `--server azuredevops@HOST`)
- ✅ **OIDC publication** — trusted publishing shipped in v1.7.0
- ✅ **Host auto-discovery, public-repository filtering, intelligent
  wordlists, rate-limit awareness, enterprise platforms** — shipped in
  v1.8.0 (banner auto-detection, `--include-public`, `--smart-wordlist`,
  GitHub rate-limit retry, Bitbucket Data Center / Azure DevOps Server
  types; cloud forges: no built-in provider — Google Cloud Source
  Repositories is End-of-Sale, AWS CodeCommit documented as a custom
  `--server` recipe)

---


## 🤖 AI-Assisted Development

This project was developed with the assistance of AI tools, most notably **Cursor IDE**, **Claude Code**, and **Qwen3-Coder**. These tools helped accelerate development and improve velocity. All AI-generated code has been carefully reviewed and validated through human inspection to ensure it aligns with the project’s intended functionality and quality standards.

---
## 🤝 Contributing

We welcome contributions! Please see our [Contributing Guidelines](CONTRIBUTING.md) for details.

### Development Setup

```bash
# Clone and setup
git clone https://github.com/cyfinoid/keychecker
cd keychecker

# Install uv and setup development environment
./scripts/install.sh
./scripts/setup-dev.sh

# Run tests
./scripts/test.sh
```

#### Development Workflow
1. Fork the repository
2. Create a feature branch
3. Make your changes
4. Add tests for new functionality
5. Run the test suite: `./scripts/test.sh`
6. Submit a pull request

For detailed development instructions, see [scripts/README.md](scripts/README.md).

---

## 💬 Community & Discussion

Join our Discord server for discussions, questions, and collaboration:

**[Join our Discord Server](https://discord.gg/7trkcUFrgR)**

Connect with other security researchers, share your findings, and get help with KeyChecker usage and development.

---

## 🙏 Acknowledgments & Contributions

### Contributors

We'd like to thank the following contributors for their valuable input and support:

- **[Kumar Ashwin](https://github.com/0xcardinal/)** - Initial ideation and help with PoC building
- **[Pragyan Tiwari](https://github.com/prgyn8/)** - CI improvements via [PR #5](https://github.com/cyfinoid/keychecker/pull/5): uv cache integration (`enable-cache` on all CI jobs) and the switch from flake8+black to [ruff](https://docs.astral.sh/ruff/) for linting and formatting (adapted rather than merged directly; credited in the workflow comments and `pyproject.toml`)

---

## 📄 License

This project is licensed under the GNU General Public License v3 (GPLv3) - see the [LICENSE](LICENSE) file for details.

---

## ⚠️ Disclaimer

This tool is designed for security auditing and penetration testing of systems you own or have explicit permission to test. Always ensure you have proper authorization before using this tool against any systems or keys you don't own.

The authors are not responsible for any misuse of this software.

---

## 🔬 Cyfinoid Research

**Cutting-Edge Software Supply Chain Security Research**

Pioneering advanced software supply chain security research and developing innovative offensive security tools for the community.

This tool is part of our free research toolkit - helping security researchers and penetration testers identify next steps after discovering SSH private keys.

### 🌐 Software Supply Chain Focus

Specializing in software supply chain attacks, CI/CD pipeline security, and offensive security research.

Our research tools help organizations understand their software supply chain vulnerabilities and develop effective defense strategies.

### 🎓 Learn & Explore

Explore our professional training programs, latest research insights, and free open source tools developed from our cutting-edge cybersecurity research.

**[Upcoming Trainings](https://cyfinoid.com/trainings/#upcoming-trainings)** | **[Read Our Blog](https://cyfinoid.com/blog/)** | **[Open Source by Cyfinoid](https://cyfinoid.com/open-source/)**

Hands-on training in software supply chain security, CI/CD pipeline attacks, and offensive security techniques

© 2025 Cyfinoid Research. KeyChecker - Free Software Supply Chain Security Research Tool
