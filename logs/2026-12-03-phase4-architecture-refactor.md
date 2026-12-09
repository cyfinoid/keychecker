# 2026-12-03 — Phase 4 architecture refactor (PLAN): registry + template + dedup, net −1,065 lines

## Symptom / target

- Adding a provider touched 5 places (plugin, __init__, validator dict,
  cli lists, README).
- `validate_key`'s ~40-line decision tree copy-pasted across providers.
- 15+ providers hardcoded `git@host:...` URLs despite `build_repo_url`.
- Heuristic org-discovery duplicated verbatim (GitHub ↔ Hugging Face).

## Change (all behavior-preserving; golden harness + 321 tests green)

- `tests/test_output_golden.py` (FIRST): byte-exact human/CSV/URL outputs
  captured from pre-refactor behavior, incl. current quirks (`❌ None`).
- `keychecker/plugins/registry.py` (new): `ProviderSpec` rows (name, class,
  host, login_user, default, username_extraction). `cli.ALL_PROVIDERS` /
  `DEFAULT_PROVIDERS` and `ServerValidator.providers` derive from it
  (GitHub's api_token passed through post-construction with a Phase-5
  TODO). Lockstep tests enforce registry ↔ CLI ↔ validator.
- `BaseGitProvider`: shared `_DENIED_PATTERNS` / `_UNREACHABLE_PATTERNS` /
  `_SUCCESS_PATTERNS` + `validate_key` template + `identify_user` default.
  Providers keep only `_match_success` overrides (11) or plain
  `_SUCCESS_PATTERNS` (9: 7 formulaic + azuredevops + …). Genuine
  overrides kept: generic, GitLabSelfHosted, GiteaSelfHosted, GHE.
- `build_repo_url` gains `path_template` (`{owner}/{repo}` Launchpad,
  `~{owner}/{repo}` SourceHut, `v3/{owner}/{repo}` ADO) and `login_user`
  (Assembla: login `Git`, URL `git@`). All hardcoded URLs replaced
  (`grep 'repo_url = f"'` → 0).
- Heuristic org-discovery lifted verbatim into the base class; GitHub's
  copy deleted; HuggingFace delegates (90% coverage, was 15%).

## Bugs in my own conversion tooling (caught by gates)

- Indent doubling on URL replacement → reindent pass.
- `del output` before using `output` in `_match_success` → UnboundLocalError.
- Anchor insertion landed mid-`__init__` in github.py (post-super init
  lines orphaned as dead code after `return None`) → moved back into
  `__init__`; audited all other conversions (only github affected).
- gitea/gitlab dual-class files: first-anchor scoping + guard that the
  override lands inside the SaaS class.
- codeberg/bitbucket missing module-level `import re` (was method-local).

## Commands

    pytest tests/ -q --cov=keychecker   # 321 passed, 76% (floor 74)
    ruff check / format --check; mypy keychecker/
    diff <(help from HEAD) <(help now)  # byte-identical
    git diff --stat                     # 416+/1481−

## Verification

- Golden harness (byte-exact) green at every step.
- Fresh-eyes subagent review: A/B probe (247 banner cases, HEAD vs tree)
  caught 1 REAL regression — gitee lost its extractor fallback in the
  `_match_success` conversion; restored + regression test (322 tests).
  2 MINOR dispositioned: validator dict order now follows registry
  (== HEAD cli order; only the unsupported-server ValueError text
  reorders — accepted/documented); dead-branch literal cosmetic. All
  other claims verified line-by-line vs HEAD (overrides, ordering,
  registry set, 19 URLs, heuristic dedup, goldens valid vs HEAD code).

## Notes

- `api_available` / `api_token_provided` JSON fields unchanged.
- README provider table still hand-maintained; a generator script is an
  optional follow-up (PLAN 4.1 "optionally").
