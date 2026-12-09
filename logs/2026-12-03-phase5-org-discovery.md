# 2026-12-03 — Phase 5 org discovery (PLAN): capability metadata, token-gated APIs, schema_version

## Symptom / target

- 14 providers returned silent empty org discovery (`TODO` stubs).
- Discovery capability was undocumented; JSON gave no "why not".
- JSON output had no schema version for consumers.

## Lookup-table verification (changed the plan!)

Live probes (curl status codes + webfetch, 2026-12-03):

| Probe | Result | Meaning |
|---|---|---|
| gitea.com/api/v1/users/lunny | 200 | profiles public |
| gitea.com/api/v1/users/lunny/orgs | **401** | orgs need auth |
| codeberg.org/api/v1/users/forgejo(/orgs) | 200 / **401** | same |
| notabug.org/api/v1/version | 404 | API disabled server-side |
| gitee.com/api/v5/users/{guess}/orgs | 404 ×3 | inconclusive (username guesses) |

The plan assumed the Gitea-family org endpoints were public — they are not.
Only GitHub's org API is truly public. Shipped the honest version:
capability metadata + tokens + reporting.

## Change

- `ORG_DISCOVERY_CAPABILITY` ClassVar per provider (github "api",
  huggingface "heuristic", gitea/codeberg/gitee "token-required",
  everything else "none"); registry mirrors via class attrs.
- Base: default `discover_organizations` (non-abstract, []); honest keys
  (`org_discovery_capability`, `org_discovery_note`) on every
  `discover_organizations_only` return; auto-discovery skipped for
  "none" / token-less "token-required"; `discovery_method` claims
  "heuristic" only when discovery ran; `_fetch_json` +
  `_fetch_gitea_family_orgs` helpers.
- gitea/codeberg/gitee: `api_token` param + org clients
  (`--gitea-token`/`--codeberg-token`/`--gitee-token` +
  GITEA_TOKEN/CODEBERG_TOKEN/GITEE_TOKEN env vars).
- 14 TODO stub overrides deleted; self-hosted overrides kept.
- `json_doc["schema_version"] = 1` + README docs (options, capability
  table, schema note).

## Bugs in my own tooling (caught by gates)

- Capability attr inserted mid-`__init__` in github.py (post-super lines)
  → moved to class level; audited the other four.
- gitea/codeberg signature replacement silently missed (no assert) →
  `api_token` undefined in `__init__` → 29 failures; fixed with precise
  edits.
- gitea/codeberg/gitee client insertion duplicated the old TODO stub defs
  (client landed before test_repository_access, stub still later in file
  → stub shadowed the client for gitee) → stubs deleted, def counts
  verified.
- FakeProvider test fixture needed `ORG_DISCOVERY_CAPABILITY = "heuristic"`
  (base now skips discovery for "none").
- discovery_method honesty: "manual+heuristic" claimed heuristic ran when
  it didn't → base tracks `ran_auto`.

## Commands

    curl -s -o /dev/null -w '%{http_code}' <endpoint>   # probes above
    pytest tests/ -q --cov=keychecker                   # 338 passed, 77%
    ruff check --fix / format; mypy keychecker/; aidc-scan

## Verification

- 338 passed (322 → 338); ruff/mypy/aidc-scan clean.
- Fresh-eyes review: 2 REAL fixed (GHE inherited "api" capability →
  "none" + test coverage; github override missing org_discovery_note ×3
  dicts) + MINORs handled (shared `_auto_discovery_blocker` gate now
  also covers discover_repositories; note rendered in human output;
  registry comment accuracy). Gitee endpoint stays flagged.

## Notes

- NotABug deliberately "none": server-side API disabled — documented.
- Gitee client pending official-docs re-verification (no real token /
  valid username available for a live probe).
