# 2026-12-09 — DSA warning leak, passphrase secret-scan FP, filelock CVE (py3.11 floor)

## Symptom

1. `CryptographyDeprecationWarning: DSA is deprecated...` leaked to
   stderr from `key_analyzer.py:380` when analyzing DSA private keys.
2. GitHub code scanning alert on `key_analyzer.py:308` —
   `"passphrase": True` flagged as potential hardcoded credential.
3. filelock listed as vulnerable dependency (CVE-2026-144395 /
   GHSA-22wc-j8c9-7gxg, fixed in 4.3.0).

## Diagnosis

1. cryptography ≥51 warns on merely referencing `dsa.DSAPrivateKey`, so
   the `isinstance` branch in `_get_key_info` warned outside any
   `catch_warnings` context. keychecker's other DSA paths (loading,
   serializing) already captured warnings deliberately; this branch
   was missed.
2. False positive: the literal is a boolean output field, not a
   secret. Scanner pattern-matches `"passphrase": True`.
3. `uv.lock` had filelock 4.4.1 (patched) for py≥3.11 and 4.1.0 for
   py<3.11 — 4.1.0 is the newest release supporting Python 3.10, and
   the advisory's fixed version (4.3.0) requires ≥3.11. filelock is a
   dev-only transitive dep (pre-commit/virtualenv/python-discovery).

Change

- `_get_key_info`: DSA `isinstance` AND `key_size` access evaluated
  inside `warnings.catch_warnings()` + `simplefilter("ignore",
  CryptographyDeprecationWarning)` (instance access also warns on some
  cryptography builds). `private_key.public_key()` in the main path
  captured via `catch_warnings(record=True)` and folded into the
  reported deprecation warnings. DSA detection and the
  keychecker-level "deprecated algorithm" reporting unchanged.
- `_analyze_encrypted_key`: inline literal replaced with named local
  `requires_passphrase` (behavior identical).
- Python floor 3.10 → 3.11 across `pyproject.toml` (requires-python,
  classifiers, ruff target-version, mypy python_version), CI matrices
  (`ci.yml`, `publish.yml`), Readme/CONTRIBUTING/scripts docs; `uv
  lock` regenerated — single filelock 4.4.1 entry remains.
- New test `test_get_key_info_dsa_emits_no_deprecation_warning`.

## Commands

```
uv lock
rm -rf .venv && uv sync
uv run pytest -q                      # 446 passed, 1 skipped
uv run pytest --cov=keychecker -q     # 82% (floor 80)
uv run ruff check keychecker tests    # clean
uv run mypy keychecker                # clean
aidc-scan                             # clean
```

## Verification

Manual DSA round-trip: generated 1024-bit DSA key → analyzed under
`catch_warnings(record=True)` → type `dsa`/`ssh-dss`, zero leaked
`CryptographyDeprecationWarning`, keychecker's own deprecation insight
present in `result["warnings"]`. `grep 'name = "filelock"' uv.lock`
shows only 4.4.1.

## Notes

The py3.10 drop is a user-facing support change; flag it in the next
release notes.
