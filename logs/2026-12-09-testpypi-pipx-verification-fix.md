# 2026-12-09 — TestPyPI publish check: pipx installed 1.6.0 instead of 1.8.0-rc1

## Symptom / goal

Manual `workflow_dispatch` publish of 1.8.0-rc1 to TestPyPI ran green
through publish, then failed in "Test installation methods from
TestPyPI":

```
📋 Expected uploaded version: 1.8.0-rc1
📋 pip installed version: 1.8.0-rc1
📋 pipx installed version: 1.6.0
📋 uv installed version: 1.8.0-rc1
❌ Error: Version mismatch detected in installed packages!
```

Goal: determine whether the TestPyPI publication or the verification
step is at fault, and fix the step.

## Diagnosis

- pip and uv both installed 1.8.0-rc1 from TestPyPI — the publication
  itself worked.
- 1.6.0 is exactly the latest stable keychecker on real PyPI (checked
  via the PyPI JSON API), so pipx resolved the highest stable it could
  see and skipped the pre-release.
- Reproduced on this machine with pipx 1.19.4 (current latest; the CI
  job installs pipx unpinned): the workflow's exact command installs
  1.6.0.
- pipx logs for failing resolutions say "Fatal error from **uv**
  prevented installation" — modern pipx delegates package resolution to
  uv. Two consequences:
  1. pip's `--pre` flag inside `--pip-args` is not honored by the uv
     backend → pre-releases excluded → highest stable wins.
  2. uv's default `first-index` index strategy locks each package to
     the first index that carries it; keychecker exists on real PyPI,
     so TestPyPI-only versions are invisible. A pinned install without
     a strategy change fails with uv's hint: "keychecker was found on
     https://pypi.org/simple/, but not at the requested version … use
     `--index-strategy unsafe-best-match`".
- The uv-based workflow test never hit this because it already passes
  `--index-strategy unsafe-best-match` and `--pre` to uv directly.

## Change

`.github/workflows/publish.yml`, `publish-testpypi` job only:

- All three install tests now pin the exact uploaded version
  (`"keychecker==$VERSION_INPUT"`). A `==` specifier naming a
  pre-release enables it without `--pre`, and the check verifies the
  exact published artifact instead of "latest from TestPyPI".
- pipx command rewritten:
  `pipx install --index-url https://test.pypi.org/simple/
  --pip-args="--extra-index-url https://pypi.org/simple/
  --index-strategy unsafe-best-match" "keychecker==$VERSION_INPUT"`
  (`--pre` removed — the uv backend ignores it; comment added
  explaining why).
- Top-of-file mode documentation updated to match.

`publish-pypi` untouched: `pipx install keychecker` there is stable-
only by design, which is correct for real releases.

## Commands

```bash
# reproduce (installs 1.6.0)
pipx install --index-url https://test.pypi.org/simple/ \
  --pip-args="--pre --extra-index-url https://pypi.org/simple/" keychecker

# uv hint for the pinned-but-unstrategized attempt:
#   "…use --index-strategy unsafe-best-match"

# fix (installs 1.8.0rc1)
pipx install --index-url https://test.pypi.org/simple/ \
  --pip-args="--extra-index-url https://pypi.org/simple/ --index-strategy unsafe-best-match" \
  "keychecker==1.8.0-rc1"

# same pin verified with pip venv and uv add --pre flows
pip install --pre --index-url https://test.pypi.org/simple/ \
  --extra-index-url https://pypi.org/simple/ "keychecker==1.8.0-rc1"
uv add --pre --default-index https://test.pypi.org/simple/ \
  --index https://pypi.org/simple/ --index-strategy unsafe-best-match \
  "keychecker==1.8.0-rc1"
```

## Verification

- Fixed pipx command: "installed package keychecker 1.8.0rc1";
  `keychecker --version` → "keychecker 1.8.0-rc1" — matches
  `$VERSION_INPUT` byte-for-byte, so the workflow's equality gate will
  pass.
- Pinned pip and uv flows likewise report 1.8.0-rc1; `--help` exits 0.
- Sanity: plain `pipx install keychecker` → 1.6.0, confirming the old
  failure mode and that the `publish-pypi` pipx step is unaffected.
- Environment for the repro: aarch64 CPython 3.13, pipx 1.19.4,
  network available.

## Notes

- The version gate worked as designed — it caught a wrong install, the
  publication was never wrong.
- `VERSION_INPUT` form `1.8.0-rc1` is PEP 440-normalized to `1.8.0rc1`
  by pip/uv specifiers, so the pin matches regardless of the hyphen.
- Follow-up (optional, not done): pin `keychecker==…` in the
  `publish-pypi` verification too for artifact-exact checking.
