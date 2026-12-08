# 2026-12-08 — Readme updated with v1.8.0 release details

## Target

`Readme.md` had no v1.8.0 release information: no version marker, a
Roadmap still calling the eight-phase PLAN "upcoming", and `1.0.2`
version examples.

## Change

- New "📦 Latest Release: v1.8.0 (2026-12-04)" section after the intro
  blockquote: version + date, Python 3.10+ (3.10–3.13) requirement,
  changelog link, What's New digest (batch mode, FIDO2/sk + PPK,
  custom-server upgrades, discovery features, honest org discovery,
  CI expansion).
- Roadmap: eight-phase PLAN marked **shipped in full as v1.8.0**;
  Phases 4–6 bullet flipped ▶️ → ✅ with the shipped feature names.
- `./scripts/version.sh 1.0.2` → `1.8.1`; TestPyPI rc example →
  `1.8.1-rc1`.
- Installation: "Requirements: Python 3.10+" note.

## Commands

- `git log --oneline`, `git show --stat cced356` — release commit
  didn't touch Readme.md.
- Cross-checks: `pyproject.toml`, `keychecker/__init__.py` (1.8.0),
  `cli.py`, `plugins/registry.py` (19 providers), `PLAN.md`
  (ALL PHASES IMPLEMENTED).

## Verification

- Docs-only change — no tests apply.
- Every feature claim sourced from repo files, not memory.
- aidc-scan clean.

## Notes

- Existing option/exit-code docs were already accurate for 1.8.0;
  left untouched. CHANGELOG.md `[Unreleased]` + DETAILED_CHANGELOG.md
  entries added per repo convention.
