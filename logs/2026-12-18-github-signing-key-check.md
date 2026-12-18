# 2026-12-18 — GitHub commit-signing key check

## Request

User request: add a check to see whether the analyzed SSH key is a
signing key for commit signing on GitHub.

## Diagnosis / Change

GitHub stores SSH authentication keys and SSH signing keys in separate
lists; `GET /users/{username}/ssh_signing_keys` is public (verified
against GitHub's OpenAPI description: "accessible by anyone", items are
`{id, key, title, created_at}`). A signing-only key fails SSH auth, so
username resolution also needs `--github-user` or a token (`GET /user`).

- `keychecker/plugins/github.py`: `check_signing_key()` compares the
  base64 key blob locally; fail-soft error handling; token resolution via
  `/user` with `/user/ssh_signing_keys` fallback; Enterprise override
  reports not supported.
- `keychecker/core/server_validator.py`: `check_github_signing_key()`
  delegation (returns None when provider lacks the capability).
- `keychecker/cli.py`: `--github-user` flag + validation; automatic check
  when `github` is in validation results; `github_signing_key` JSON field;
  human output section.
- `keychecker/utils/output.py`: `format_github_signing_key()`.
- Docs: `Readme.md`, `docs/security.md`, both changelogs.
- Tests: `tests/test_github_signing_key.py` (local aiohttp server, formatter,
  CLI integration, flag validation).

## Commands

```
pytest -q tests/ --cov=keychecker --cov-report=term-missing
ruff format keychecker/ tests/ && ruff check keychecker/ tests/
mypy keychecker/ tests/
keychecker /tmp/kc_key --validate github --github-user torvalds \
  --no-progress --no-banner --timeout 3 --json /tmp/kc_out.json
GITHUB_TOKEN=... keychecker /tmp/kc_key --validate github --json /tmp/kc_out2.json
```

## Verification

- Full suite: 464 passed, 12 skipped, 3 deselected; coverage 82.67%
  (floor 80).
- ruff/mypy clean.
- Live API smoke: `--github-user torvalds` → checked=true,
  is_signing_key=false, source=public. Token path resolved login via
  `GET /user` and checked the public endpoint (account: ai-anant).

## Notes

No commit made — user commits with signing. Version stays 1.8.0;
changelog entry is under `[Unreleased]`.
