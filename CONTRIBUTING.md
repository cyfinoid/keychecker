# Contributing to KeyChecker

Thanks for contributing! This guide covers setup, workflow, and the
conventions that keep the project healthy.

## Development setup

```bash
git clone https://github.com/cyfinoid/keychecker
cd keychecker

./scripts/install.sh      # Install uv (pinned version, hash-verified)
./scripts/setup-dev.sh    # Create .venv, install deps + dev tools
```

Requires Python 3.11+. Dependency management is **uv**; the pinned version
window lives in `[tool.uv]` in `pyproject.toml`.

## Running checks

```bash
./scripts/test.sh   # ruff format+check, mypy, pytest, bandit, pip-audit
```

Or individually:

```bash
uv run ruff format --check keychecker/ tests/
uv run ruff check keychecker/ tests/
uv run mypy keychecker/
uv run pytest -v tests/
```

### Test conventions

- **Hermetic**: the default suite must never touch the external network.
  Provider interactions are faked (see `tests/test_custom_server.py` for
  the argv/env-capture pattern and `tests/test_providers.py` for
  per-provider fakes).
- **Test tiers**, in increasing fidelity:

  | Tier | Files | Runs when |
  |---|---|---|
  | Unit / faked pipeline | `tests/test_*.py` (default) | every `pytest` run, all CI legs |
  | HTTP transport | `tests/test_org_api_http.py` — real aiohttp server on 127.0.0.1 | every `pytest` run, all CI legs |
  | Loopback sshd e2e | `tests/test_e2e_sshd.py` (`e2e` marker) — real sshd + real `ssh`/`git` subprocesses on 127.0.0.1 | every run where `sshd` exists (linux; installed for the CI ubuntu leg, skips with a reason elsewhere) |
  | Live provider smoke | `tests/test_live_smoke.py` (`live` marker) — real github.com/gitlab.com | opt-in only: `KEYCHECKER_LIVE_TESTS=1 uv run pytest -m live` (CI: weekly cron / manual dispatch) |

  End-to-end behavior that fakes cannot prove — the real ssh handshake,
  GitHub-style "success banner but exit 1", real `git ls-remote`
  transport, HTTP wire headers — belongs in the tiers above, not in
  another fake.
- **Self-contained fixtures**: private-key fixtures are generated in-test
  (`tests/conftest.py`); there is no `test_keys/` directory and tests must
  not depend on untracked files.
- New behavior ships with tests covering the happy path, edge cases, and
  error handling.

## Workflow

1. Fork / branch from `main`.
2. Make your change in small, focused commits
   (conventional-commit style: `feat:`, `fix:`, `docs:`, `chore:`,
   `refactor:`, `test:` — see `git log` for examples).
3. Add tests for new functionality.
4. Run `./scripts/test.sh` — ruff, mypy, and pytest must pass; bandit and
   pip-audit findings are surfaced as warnings and should be triaged
   (fixed or justified) rather than ignored.

### Pre-commit hooks

Local pre-commit hooks run the same ruff rules and version as CI before each commit (pre-commit lints all Python files, CI scopes to keychecker/ and tests/):

```bash
uv run pre-commit install     # activate for this repo
uv run pre-commit run --all-files
```

The hook rev is pinned to the same ruff version as the dev group — bump
`.pre-commit-config.yaml` and the `ruff` dev dependency together.
5. Update both changelogs (see below).
6. Open a pull request.

## Changelogs

Every meaningful change updates **both**:

- `CHANGELOG.md` — one high-level bullet under `[Unreleased]` and the right
  heading (Added / Changed / Deprecated / Removed / Fixed / Security),
  [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) format.
- `DETAILED_CHANGELOG.md` — a dated long-form entry (what / why / how /
  commands / verification), newest first.

Trivial changes (typos, formatting) don't need changelog entries.

## Documentation

- User-facing flags and behaviors must be reflected in `Readme.md`.
- Security-relevant behavior (data handling, tradeoffs) belongs in
  `docs/security.md`.
- Contributor-facing docs: this file and `scripts/README.md`.

## Adding a provider

KeyChecker uses a plugin architecture:

1. Create a provider class in `keychecker/plugins/` inheriting from
   `BaseGitProvider`.
2. Implement `validate_key()`, `identify_user()`,
   `discover_organizations()`, and `test_repository_access()`.
3. Register it in `keychecker/plugins/__init__.py` and
   `keychecker/core/server_validator.py` (`ServerValidator.__init__`), and
   add the name to `ALL_PROVIDERS` in `keychecker/cli.py`.
4. Add the server to the Supported Servers table in `Readme.md`.
5. Add banner-driven unit tests in `tests/test_providers.py`.

> Note: a declarative provider registry (single source of truth) is planned
> in `PLAN.md` Phase 4.1 — the list of touch-points above will shrink then.

## Questions

Join the [Discord server](https://discord.gg/7trkcUFrgR) or open a
[discussion/issue](https://github.com/cyfinoid/keychecker/issues).

## License

By contributing you agree that your contributions are licensed under the
GPLv3 (see `LICENSE`).
