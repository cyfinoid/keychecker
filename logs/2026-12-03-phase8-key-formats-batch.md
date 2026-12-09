# 2026-12-03 — Phase 8 (PLAN): FIDO2/sk keys, PuTTY PPK analysis, batch mode

## Target

- 8.1 FIDO2/sk key support (verified correctness bug: sk keys aborted the
  run before validation) · 8.2 PuTTY PPK analysis · 8.3 batch mode

## Change

- key_analyzer: `_read_sshstr` wire-format reader;
  `_parse_openssh_container`; `_parse_sk_public_blob`; structural
  `_analyze_sk_key` (type ed25519-sk/ecdsa-sk, application, bits,
  fingerprints, public line, hardware_backed in key + security);
  `_analyze_ppk_key` (v2/v3 headers, public-lines blob → type/fingerprints/
  public line, `validation_skipped` + puttygen-conversion warning);
  `analyze_key_file` hooks — PPK detected before the loader loop, sk
  detected structurally from the container's public blob (deliberately
  NOT exception-shape dependent).
- cli: `run_analysis(args, doc_sink=)` — batch appends the per-key doc
  instead of writing args.json; `run_batch` (sequential per-key runs,
  concurrent provider validation per key) with SystemExit-trapping error
  isolation, combined JSON (schema_version 1, batch: true,
  summary.exit_codes), exit aggregation 4>3>2>1>0; `_discover_key_files`
  skips dotfiles + *.pub; batch rejects --discovery/--smart-wordlist.

## Incident

The analyzer methods were first pasted into plugins/base.py (`_fetch_json`
exists in both files — wrong anchor); reverted and re-anchored into
key_analyzer.py.

## Debugging notes

- PPK version lives in the header NAME ("PuTTY-User-Key-File-3:"), not
  the value — first parse produced "putty-ppk-vEd25519".
- Batch error isolation: single-key `print_error` sys.exits — the batch
  loop must trap SystemExit per key.
- CLI e2e tests calling cli.main() must be sync (asyncio.run inside a
  running loop exits 1 silently under json_stdout).

## Commands

    pytest tests/ -q --cov=keychecker   # 398 passed, 80% (floor 74)
    ruff check / format; mypy keychecker/ tests/; aidc-scan

## Verification

- All gates clean. Fresh-eyes review: 1 REAL fixed (sk public-blob
  field order contradicted PROTOCOL.u2f — application LAST; reviewer
  verified fingerprints against ssh-keygen) + 4 MINORs addressed
  (discovery gate, validation_skipped in JSON, batch --json - stdout
  rejection, security-section normalization). 399 passed post-fix.
- sk fingerprints proven distinct per key; ed25519/ecdsa/encrypted
  variants; PPK v2/v3 + RSA mapping + garbage error.

## Notes

- PPK validation skipped rather than converted (per-algorithm crypto +
  MAC verification); analysis fully functional.
- Batch runs keys sequentially for readable output; cross-key
  parallelism is a possible follow-up flag.
