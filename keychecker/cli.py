"""
Command-line interface for KeyChecker.
"""

import argparse
import asyncio
import copy
import csv
import json
import os
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

from keychecker.core.key_analyzer import SSHKeyAnalyzer
from keychecker.core.server_validator import ServerValidator, detect_server_type
from keychecker.plugins.generic import GenericSSHProvider
from keychecker.plugins.registry import DEFAULT_PROVIDER_NAMES, PROVIDER_NAMES
from keychecker.utils.output import OutputFormatter
from keychecker.wordlist import resolve_wordlist
from keychecker import __version__

# Full set of providers, in display order — single source of truth is the
# plugin registry (PLAN 4.1); these aliases keep the historical names that
# tests and `--validate` expansion use.
ALL_PROVIDERS = PROVIDER_NAMES

# Providers validated when neither --validate nor --no-validate is given.
DEFAULT_PROVIDERS = DEFAULT_PROVIDER_NAMES

# Keyword accepted by --validate to expand to ALL_PROVIDERS.
ALL_KEYWORD = "all"

# Software types accepted for custom server targets (--server/--servers-file).
# "generic" handles any SSH git server without product-specific parsing;
# bitbucket/azuredevops cover Bitbucket Data Center and Azure DevOps Server
# (PLAN 6.6).
CUSTOM_SERVER_TYPES = [
    "gitlab",
    "gitea",
    "github",
    "generic",
    "bitbucket",
    "azuredevops",
]


def _parse_validate(value: str) -> List[str]:
    """Parse a comma-separated ``--validate`` value into a list of providers.

    Accepting a single (comma-separated) token instead of ``nargs="*"`` means
    ``--validate`` never swallows the following ``key_file`` positional, so
    ``keychecker --validate all <file>`` works regardless of argument order.
    """
    allowed = ALL_PROVIDERS + [ALL_KEYWORD]
    providers = [p.strip() for p in value.split(",") if p.strip()]
    if not providers:
        raise argparse.ArgumentTypeError("no providers specified")
    invalid = [p for p in providers if p not in allowed]
    if invalid:
        raise argparse.ArgumentTypeError(
            "invalid provider(s): {}; choose from: {}".format(
                ", ".join(invalid), ", ".join(allowed)
            )
        )
    return providers


def _normalize_orgs(org_values: Any) -> List[str]:
    """Flatten ``--org`` values into a deduped, ordered list of org names.

    ``--org`` uses ``action="append"`` and each value may itself be
    comma-separated, so a single call site can accept both ``--org a --org b``
    and ``--org a,b``.
    """
    orgs: List[str] = []
    seen = set()
    for value in org_values or []:
        for org in value.split(","):
            org = org.strip()
            if org and org not in seen:
                seen.add(org)
                orgs.append(org)
    return orgs


def _append_csv_row(csv_path: str, row: List[str]) -> None:
    """Append a single CSV row to ``csv_path`` (created if missing)."""
    with open(csv_path, "a", newline="") as f:
        csv.writer(f).writerow(row)


def _parse_server_spec(spec: str) -> Dict[str, Any]:
    """Parse a ``[TYPE@]HOST[:PORT]`` custom server target (issue #63).

    TYPE selects the banner-parsing provider; when TYPE is omitted the
    server type is auto-detected from the SSH banner (PLAN 6.4); see
    ``CUSTOM_SERVER_TYPES`` for the accepted values. HOST must be a plain
    hostname or IP; PORT defaults to 22.

    Returns:
        ``{"type": str, "hostname": str, "port": int}``

    Raises:
        ValueError: when the specification is malformed or TYPE is unknown
    """
    text = spec.strip()
    if not text:
        raise ValueError("empty server specification")

    server_type = "auto"
    target = text
    if "@" in text:
        head, _, target = text.partition("@")
        server_type = head.strip().lower()
        if not server_type:
            raise ValueError(f"missing server type in {spec!r}")
        if server_type not in CUSTOM_SERVER_TYPES:
            raise ValueError(
                "unknown server type {!r}; choose from: {}".format(
                    head, ", ".join(CUSTOM_SERVER_TYPES)
                )
            )

    if "@" in target:
        raise ValueError(f"unexpected '@' in {spec!r}")

    host, has_port, port_text = target.partition(":")
    # Hostnames are case-insensitive; canonicalize so registry lookups
    # (which use .lower()) always match.
    host = host.strip().lower()
    if not host or not re.fullmatch(r"[A-Za-z0-9._-]+", host):
        raise ValueError(f"invalid hostname in {spec!r}")

    port = 22
    if has_port:
        if not port_text.isdigit():
            raise ValueError(f"invalid port {port_text!r} in {spec!r}")
        port = int(port_text)
        if not 1 <= port <= 65535:
            raise ValueError(f"port out of range in {spec!r}")

    return {"type": server_type, "hostname": host, "port": port}


def load_servers_file(path: str) -> List[str]:
    """Read newline-separated custom server specs from ``path``.

    One ``[TYPE@]HOST[:PORT]`` spec per line. Blank lines are skipped and
    anything from ``#`` onwards is treated as a comment (so entries can be
    annotated or disabled inline). Returns the raw spec strings; parsing
    happens in ``_merge_server_specs``.
    """
    specs: List[str] = []
    with open(path, "r") as f:
        for line in f:
            line = line.split("#", 1)[0].strip()
            if line:
                specs.append(line)
    return specs


def _merge_server_specs(
    cli_values: Any, file_values: List[str]
) -> List[Dict[str, Any]]:
    """Parse, merge, and dedupe custom server targets.

    CLI targets come first (each ``--server`` value may itself be
    comma-separated), then ``--servers-file`` entries in file order. Blank
    lines and ``#`` comment lines in ``file_values`` are skipped. Duplicates
    by (type, hostname, port) keep their first occurrence, so the same spec
    on the flag and in the file is validated once. Raises ``ValueError`` on
    the first invalid spec.
    """
    raw: List[str] = []
    for value in cli_values or []:
        raw.extend(part.strip() for part in value.split(",") if part.strip())
    raw.extend(
        line.split("#", 1)[0].strip()
        for line in file_values
        if line.split("#", 1)[0].strip()
    )

    specs: List[Dict[str, Any]] = []
    seen = set()
    for item in raw:
        parsed = _parse_server_spec(item)
        key = (parsed["type"], parsed["hostname"], parsed["port"])
        if key not in seen:
            seen.add(key)
            specs.append(parsed)
    return specs


def _write_json_output(path: str, doc: Dict[str, Any]) -> None:
    """Write the JSON summary document to ``path`` ('-' means stdout)."""
    text = json.dumps(doc, indent=2, sort_keys=True)
    if path == "-":
        print(text)
    else:
        with open(path, "w") as f:
            f.write(text + "\n")


def create_parser() -> argparse.ArgumentParser:
    """Create and configure the argument parser."""
    parser = argparse.ArgumentParser(
        prog="keychecker",
        description=(
            "SSH private key fingerprinting and Git hosting repository discovery tool"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  keychecker ~/.ssh/id_ed25519                      # Analyze key + validate all servers
  keychecker -i ~/.ssh/id_ed25519                   # Analyze key + validate all servers
  keychecker ~/.ssh/id_ed25519 --no-validate       # Analyze key only
  keychecker ~/.ssh/id_rsa --validate github       # Validate against GitHub only
  keychecker --validate all ~/.ssh/id_rsa          # 'all' works before the key too
  keychecker ~/.ssh/id_rsa --validate github,gitlab  # Comma-separate multiple servers
  keychecker ~/.ssh/id_rsa --validate github --discovery repo_names.txt
  keychecker ~/.ssh/id_rsa --validate github --discovery repos.txt --org acme
  keychecker ~/.ssh/id_ed25519 --server gitlab@git.corp.com:2222 --ssh-user git
  keychecker ~/.ssh/id_rsa --servers-file servers.txt
  keychecker ~/.ssh/id_rsa --public-out public_key.pub
  keychecker --version                              # Show version information

Exit codes:
  0 - success
  1 - runtime/IO/argument error
  2 - all servers unreachable
  3 - repository discovery attempted, no repositories found
  4 - key parsed but flagged (deprecated/insecure)
        """,
    )

    # Positional argument for key file (optional if -i is used)
    parser.add_argument("key_file", nargs="?", help="Path to private key file")

    # Optional explicit input flag
    parser.add_argument(
        "-i",
        "--input",
        help="Path to private key file (alternative to positional argument)",
    )

    # Validation and discovery options
    parser.add_argument(
        "--validate",
        metavar="PROVIDERS",
        type=_parse_validate,
        help=(
            "Comma-separated server(s) to validate against, e.g. 'github' or "
            "'github,gitlab' (default: core providers). Use 'all' to validate "
            "against every supported provider. "
            "Optional/regional providers: gitee(chinese), coding(chinese), "
            "codeup(chinese), gitflic(russian). "
            "When used with --discovery, specifies which server to use for "
            "repository discovery."
        ),
    )

    parser.add_argument(
        "--no-validate",
        action="store_true",
        help="Skip server validation (only analyze key locally)",
    )

    # Repository discovery options
    parser.add_argument(
        "--discovery",
        help=(
            "File with candidate repository names (not usernames). When "
            "specified (or with --smart-wordlist), enables repository "
            "discovery mode. When omitted together with --smart-wordlist, "
            "a bundled default wordlist is used."
        ),
    )

    parser.add_argument(
        "--smart-wordlist",
        action="store_true",
        help=(
            "Augment the repository wordlist with candidates generated "
            "from the discovered username/organizations (e.g. acme → "
            "acme-backup, acme-docs, …). Without --discovery, a bundled "
            "default wordlist is used as the base."
        ),
    )

    parser.add_argument(
        "--include-public",
        action="store_true",
        help=(
            "Keep publicly-readable repositories in the discovery results "
            "(default: skipped via an anonymous HTTPS probe where the "
            "provider's HTTPS layout is known — GitHub, GitLab, Gitea, "
            "Codeberg, Hugging Face)"
        ),
    )

    parser.add_argument(
        "--org",
        metavar="ORG",
        action="append",
        help=(
            "Organization name to target for repository discovery instead of "
            "(or in addition to) API-discovered orgs. Repeatable and accepts "
            "comma-separated values (e.g. --org acme --org foo,bar). By default "
            "these are merged with auto-discovered orgs; pass --no-org-discovery "
            "to use only the provided org(s). Requires --discovery."
        ),
    )

    parser.add_argument(
        "--no-org-discovery",
        action="store_true",
        help=(
            "Skip automatic organization discovery and use only the org(s) given "
            "with --org. Requires --org."
        ),
    )

    # Custom server options (issue #63)
    parser.add_argument(
        "--server",
        metavar="TARGET",
        action="append",
        help=(
            "Custom server target to validate the key against, instead of "
            "(or in addition to) built-in providers. Format: "
            "[TYPE@]HOSTNAME[:PORT] where TYPE is gitlab, gitea, github, "
            "generic, bitbucket or azuredevops. When TYPE is omitted the "
            "server type is auto-detected from the SSH banner. Repeatable "
            "and accepts comma-separated values (e.g. --server "
            "gitlab@git.corp.com:2222 --server gitea@git.dev.net,git.corp.net)."
        ),
    )

    parser.add_argument(
        "--servers-file",
        metavar="FILE",
        help=(
            "File with custom server targets, one [TYPE@]HOSTNAME[:PORT] "
            "spec per line. Blank lines and # comments are ignored. Merged "
            "with --server targets."
        ),
    )

    parser.add_argument(
        "--use-ssh-config",
        action="store_true",
        help=(
            "Honor ~/.ssh/config for custom --server/--servers-file targets "
            "(host aliases, ProxyJump/ProxyCommand, IdentityFile). The "
            "host-key checking posture is unchanged."
        ),
    )

    parser.add_argument(
        "--ssh-user",
        metavar="NAME",
        default=None,
        help=(
            "SSH login username for custom server targets, for deployments "
            "that changed it from the default 'git' (e.g. --ssh-user code). "
            "Requires --server or --servers-file; built-in providers always "
            "use their own login user."
        ),
    )

    # API options
    parser.add_argument(
        "--github-token",
        help=(
            "GitHub API token for enhanced organization discovery "
            "(or set GITHUB_TOKEN env var)"
        ),
    )
    parser.add_argument(
        "--github-user",
        metavar="USERNAME",
        help=(
            "GitHub username to check for a commit-signing key match. "
            "Needed when the key is registered only as a signing key (SSH "
            "authentication fails, so the username cannot be read from the "
            "banner). Uses GitHub's public /users/USERNAME/ssh_signing_keys "
            "endpoint; requires GitHub validation (not --no-validate)."
        ),
    )
    parser.add_argument(
        "--gitea-token",
        help=(
            "Gitea.com API token for organization discovery — required "
            "(endpoint returns 401 without it); or set GITEA_TOKEN env var"
        ),
    )
    parser.add_argument(
        "--codeberg-token",
        help=(
            "Codeberg API token for organization discovery — required "
            "(endpoint returns 401 without it); or set CODEBERG_TOKEN env var"
        ),
    )
    parser.add_argument(
        "--gitee-token",
        help=(
            "Gitee API token for organization discovery — required; "
            "or set GITEE_TOKEN env var"
        ),
    )

    parser.add_argument(
        "--no-progress",
        action="store_true",
        help="Disable progress bars during repository discovery",
    )

    # Output options
    parser.add_argument("--public-out", help="Save derived public key to file")

    parser.add_argument(
        "--csv",
        metavar="FILE",
        help=(
            "Append a CSV summary row for this key to FILE. Columns: "
            "key path, SHA256 fingerprint, then one 'provider:username' entry per "
            "identified account, or a single 'N' if no username was found. "
            "Note: custom server names may contain colons (e.g. "
            "'gitlab-host:2222:user'), so consumers should split on the "
            "LAST colon."
        ),
    )

    parser.add_argument(
        "--json",
        metavar="FILE",
        help=(
            "Write a machine-readable JSON summary to FILE ('-' for stdout). "
            "With '-', human-readable output is suppressed so stdout contains "
            "only JSON. Includes key analysis, validation, and organization/"
            "repository discovery results. Written only when the key parses."
        ),
    )

    parser.add_argument(
        "--no-banner", action="store_true", help="Suppress banner output"
    )

    # Connection options
    parser.add_argument(
        "--timeout", type=int, default=5, help="Per-connection timeout (default: 5s)"
    )

    parser.add_argument(
        "--concurrency", type=int, default=10, help="Parallel connections (default: 10)"
    )

    # Debug options
    parser.add_argument("-v", "--verbose", action="store_true", help="Debug/trace logs")

    # Version option
    parser.add_argument(
        "-V", "--version", action="version", version=f"keychecker {__version__}"
    )

    return parser


async def run_analysis(args: Any, doc_sink: Optional[List[Dict]] = None) -> int:
    """Run the key analysis with the given arguments.

    When ``doc_sink`` is a list (batch mode, PLAN 8.3), the per-key JSON
    document is appended to it instead of being written to ``args.json``.
    """
    # Get API tokens from CLI args or environment
    github_token = args.github_token or os.environ.get("GITHUB_TOKEN")
    gitea_token = getattr(args, "gitea_token", None) or os.environ.get("GITEA_TOKEN")
    codeberg_token = getattr(args, "codeberg_token", None) or os.environ.get(
        "CODEBERG_TOKEN"
    )
    gitee_token = getattr(args, "gitee_token", None) or os.environ.get("GITEE_TOKEN")

    # Initialize components
    analyzer = SSHKeyAnalyzer()
    validator = ServerValidator(
        timeout=args.timeout,
        concurrency=args.concurrency,
        github_token=github_token,
        gitea_token=gitea_token,
        codeberg_token=codeberg_token,
        gitee_token=gitee_token,
        show_progress=not args.no_progress,
    )

    # Register custom server targets (issue #63); results are keyed by their
    # display names (TYPE-HOST[:PORT]) and flow through validation, CSV and
    # JSON output like any built-in provider.
    custom_specs = getattr(args, "server_specs", None) or []
    ssh_user = getattr(args, "ssh_user", None) or "git"

    formatter = OutputFormatter(no_banner=args.no_banner, verbose=args.verbose)

    # `--json -` means stdout must contain only the JSON document, so all
    # human-readable output is suppressed.
    json_stdout = bool(args.json) and args.json == "-"

    # Auto-detect server types (PLAN 6.4): a bare --server HOST (no TYPE@)
    # opens one probe connection with the generic parser and classifies the
    # banner (gitlab / gitea / bitbucket / github / generic). Unreachable
    # hosts fall back to generic.
    for spec in custom_specs:
        if spec["type"] == "auto":
            probe = GenericSSHProvider(
                hostname=spec["hostname"],
                port=spec["port"],
                username=ssh_user,
                timeout=args.timeout,
                concurrency=1,
                show_progress=False,
            )
            probe_result = await probe.validate_key(args.input_file)
            spec["type"] = detect_server_type(probe_result.get("banner") or "")
            if not json_stdout:
                formatter.print_verbose(
                    f"Auto-detected server type for {spec['hostname']}: {spec['type']}"
                )

    custom_names = (
        validator.add_custom_servers(
            custom_specs,
            ssh_user=ssh_user,
            show_progress=not args.no_progress,
            use_ssh_config=args.use_ssh_config,
        )
        if custom_specs
        else []
    )

    if custom_names and args.verbose:
        formatter.print_verbose(
            f"Custom server targets: {', '.join(custom_names)} (ssh user: {ssh_user})"
        )

    # JSON document assembled as the run progresses; written at the end.
    # schema_version: bumped on any breaking change to this document's
    # structure (PLAN 5.5). v1: initial versioned contract — consumers
    # should key automation off this, not keychecker_version.
    json_doc: Dict[str, Any] = {
        "schema_version": 1,
        "keychecker_version": __version__,
        "input": None,
        "key": None,
        "public_key": None,
        "security": None,
        "insights": None,
        "warnings": None,
        "validation_skipped": None,
        "validation": None,
        "github_signing_key": None,
        "organization_discovery": None,
        "repository_discovery": None,
    }

    # Print banner
    if not json_stdout:
        formatter.print_banner()

    try:
        # Analyze the key
        if args.verbose:
            formatter.print_verbose(f"Analyzing key: {args.input_file}")

        analysis_result = analyzer.analyze_key_file(args.input_file)

        # Record the key analysis in the JSON document
        for section in (
            "input",
            "key",
            "public_key",
            "security",
            "insights",
            "warnings",
            "validation_skipped",
        ):
            json_doc[section] = analysis_result.get(section)

        # Print key analysis results immediately
        if not json_stdout:
            key_output = formatter.format_key_analysis(analysis_result)
            # Output here is public key metadata only: key type/bits,
            # fingerprints, the derived public key string, and the
            # passphrase YES/NO flag. No private key material or real
            # password can reach this print (the loader password argument
            # is always None, and the passphrase state is a boolean flag).
            print(key_output)
            sys.stdout.flush()  # Ensure output is displayed immediately

        # Save public key if requested
        if args.public_out and analysis_result["public_key"]["key_string"]:
            with open(args.public_out, "w") as f:
                f.write(analysis_result["public_key"]["key_string"] + "\n")
            if args.verbose:
                formatter.print_verbose(f"Public key saved to: {args.public_out}")

        # Determine which servers to validate against
        servers_to_validate = None
        if not args.no_validate:
            if args.validate is not None:
                # User specified servers explicitly (could be empty list for none)
                base_servers = (
                    list(ALL_PROVIDERS)
                    if ALL_KEYWORD in args.validate
                    else args.validate
                )
                # Custom targets are validated in addition to any built-ins.
                servers_to_validate = base_servers + custom_names
            elif custom_names:
                # Only custom targets requested — do not add default providers.
                servers_to_validate = custom_names
            else:
                # Default: validate against the core providers
                servers_to_validate = list(DEFAULT_PROVIDERS)

        # Validate against servers
        validation_results = None
        if servers_to_validate and not analysis_result.get("validation_skipped"):
            if args.verbose:
                formatter.print_verbose(
                    f"Validating against servers: {', '.join(servers_to_validate)}"
                )

            # Print validation header
            if not json_stdout:
                print("")
                print("Validation:")
                sys.stdout.flush()  # Ensure header is displayed immediately

            # Temporarily disable progress to prevent interference with validation
            for provider in validator.providers.values():
                provider._progress_enabled = False

            # Use streaming validation to show results as they complete
            validation_results = {}
            async for server_name, result in validator.validate_servers_streaming(
                args.input_file, servers_to_validate
            ):
                validation_results[server_name] = result

                # Print individual validation result immediately
                if not json_stdout:
                    validation_output = formatter.format_single_validation_result(
                        server_name, result
                    )
                    print(validation_output)
                    sys.stdout.flush()  # Ensure output is displayed immediately

            # Restore progress setting
            for provider in validator.providers.values():
                provider._progress_enabled = provider.show_progress

        if validation_results:
            json_doc["validation"] = validation_results

        # GitHub commit-signing key check: when GitHub was validated, ask
        # the public API whether this key is registered as a signing key
        # (separate list from authentication keys — signing-only keys fail
        # SSH auth yet can still sign commits). Username comes from the
        # SSH banner, --github-user, or (with a token) GET /user.
        if (
            validation_results
            and "github" in validation_results
            and not analysis_result.get("validation_skipped")
            and analysis_result["public_key"].get("key_string")
        ):
            github_val = validation_results.get("github") or {}
            github_username = None
            if github_val.get("authenticated") and github_val.get("username"):
                github_username = github_val["username"]
            if not github_username and getattr(args, "github_user", None):
                github_username = args.github_user

            signing_result = await validator.check_github_signing_key(
                analysis_result["public_key"]["key_string"], github_username
            )
            if signing_result is not None:
                json_doc["github_signing_key"] = signing_result
                if not json_stdout:
                    print(formatter.format_github_signing_key(signing_result))
                    sys.stdout.flush()

        # Add a clear line after validation to prevent progress bar interference
        if not json_stdout:
            print("")
            sys.stdout.flush()

        # Append a CSV summary row if requested
        if args.csv:
            fingerprint = analysis_result["public_key"].get("fingerprint_sha256") or ""
            csv_row = formatter.build_csv_row(
                args.input_file, fingerprint, validation_results or {}
            )
            _append_csv_row(args.csv, csv_row)
            if args.verbose:
                formatter.print_verbose(f"CSV summary row appended to: {args.csv}")

        # Run repository discovery if requested — skipped for formats ssh
        # cannot use (PuTTY PPK): validation_skipped covers org/repo
        # discovery too (fresh-eyes finding).
        repo_discovery_results = None
        org_discovery_info = None
        validation_skipped = analysis_result.get("validation_skipped")
        if (args.discovery or args.smart_wordlist) and validation_skipped:
            if not json_stdout:
                print(f"⚠️  {validation_skipped} — discovery skipped")
        elif args.discovery or args.smart_wordlist:
            # For repository discovery, we need exactly one target overall
            # (validate_args enforces this; keep the guard defensive).
            if not args.validate and custom_names:
                target_server = custom_names[0]
            elif args.validate:
                target_server = args.validate[0]
            else:
                # Defensive: validate_args rejects discovery without exactly
                # one target; print_error exits before this is ever used.
                formatter.print_error(
                    "Repository discovery requires exactly one target specified "
                    "with --validate or --server/--servers-file",
                    1,
                )
                target_server = ""

            manual_orgs = _normalize_orgs(args.org)
            discover_via_api = not args.no_org_discovery
            if args.verbose:
                formatter.print_verbose(
                    f"Running repository discovery against {target_server}"
                )
                if manual_orgs:
                    formatter.print_verbose(
                        "Using custom org(s): {} (API discovery {})".format(
                            ", ".join(manual_orgs),
                            "enabled" if discover_via_api else "disabled",
                        )
                    )

            # First, discover organizations and show them immediately
            org_discovery_info = await validator.discover_organizations_only(
                args.input_file, target_server, manual_orgs, discover_via_api
            )
            if org_discovery_info:
                json_doc["organization_discovery"] = org_discovery_info
                if not json_stdout:
                    org_output = formatter.format_organization_discovery(
                        org_discovery_info
                    )
                    print(org_output)
                    sys.stdout.flush()  # Ensure output is displayed immediately

            # Resolve the effective wordlist: --discovery file (or the
            # bundled seed list) + --smart-wordlist candidates generated
            # from the discovered username/organizations (PLAN 6.3/6.7).
            org_targets: List[str] = []
            if org_discovery_info:
                if org_discovery_info.get("username"):
                    org_targets.append(org_discovery_info["username"])
                org_targets.extend(org_discovery_info.get("organizations") or [])
            org_targets.extend(manual_orgs)
            wordlist = resolve_wordlist(
                args.discovery, args.smart_wordlist, org_targets
            )
            if args.verbose:
                formatter.print_verbose(f"Wordlist resolved: {len(wordlist)} names")
            if not wordlist:
                print(
                    "⚠️  Resolved repository wordlist is empty — nothing to "
                    "probe. Check the --discovery file contents.",
                    file=sys.stderr,
                )

            # Then run full repository discovery
            repo_discovery_results = await validator.discover_repositories(
                args.input_file,
                target_server,
                wordlist,
                manual_orgs,
                discover_via_api,
                include_public=args.include_public,
            )

            # Add a clear line after progress bars before showing results
            if not json_stdout:
                print("")
                sys.stdout.flush()

            # Print repository discovery results immediately
            if repo_discovery_results:
                json_doc["repository_discovery"] = repo_discovery_results
            if not json_stdout:
                repo_output = formatter.format_repository_discovery_results(
                    repo_discovery_results
                )
                print(repo_output)
                sys.stdout.flush()  # Ensure output is displayed immediately

        # Write the JSON summary document
        if doc_sink is not None:
            # Batch mode (PLAN 8.3): the combined document is written by the
            # batch runner after all keys are processed.
            doc_sink.append(json_doc)
        elif args.json:
            _write_json_output(args.json, json_doc)
            if args.verbose:
                formatter.print_verbose(f"JSON summary written to: {args.json}")

        # Determine exit code — precedence: a flagged key (4) survives
        # infrastructure outcomes (2/3); the security finding is the tool's
        # core output and must not be masked by transient network results.
        # (2) and (3) can coexist when discovery runs against unreachable
        # servers (per-repo errors are swallowed → empty list); (3) then
        # wins over (2), which is acceptable — both describe the run.
        exit_code = 0

        if validation_results:
            all_unreachable = all(
                not result.get("reachable", False)
                for result in validation_results.values()
            )
            if all_unreachable:
                exit_code = 2

        # Check repository discovery results
        if repo_discovery_results:
            accessible_repos = repo_discovery_results.get("accessible_repositories", [])
            if not accessible_repos:
                exit_code = 3

        # Check for security issues (highest precedence)
        if analysis_result.get("security"):
            security = analysis_result["security"]
            if security.get("deprecated") or security.get("insecure"):
                exit_code = 4

        return exit_code

    except FileNotFoundError as e:
        formatter.print_error(f"File not found: {e}", 1)
        return 1
    except ValueError as e:
        formatter.print_error(f"Invalid key or argument: {e}", 1)
        return 1
    except Exception as e:
        if args.verbose:
            import traceback

            formatter.print_verbose(f"Full traceback:\n{traceback.format_exc()}")
        formatter.print_error(f"Unexpected error: {e}", 1)
        return 1
    finally:
        # Clean up resources
        if validator:
            try:
                await validator.cleanup()
            except Exception:
                # Ignore cleanup errors - cleanup is best effort
                pass  # nosec B110


def validate_args(args: Any) -> None:
    """Validate command line arguments."""
    # Determine the input file path
    if args.input and args.key_file:
        print(
            "❌ Error: Cannot specify both positional argument and -i/--input flag",
            file=sys.stderr,
        )
        sys.exit(1)
    elif args.input:
        args.input_file = args.input
    elif args.key_file:
        args.input_file = args.key_file
    else:
        print(
            "❌ Error: Must specify a private key file either as positional argument "
            "or with -i/--input",
            file=sys.stderr,
        )
        sys.exit(1)

    # Check if input file exists
    if not os.path.exists(args.input_file):
        print(f"❌ Error: Input file not found: {args.input_file}", file=sys.stderr)
        sys.exit(1)

    # Custom server targets: parse --server values and --servers-file (issue #63)
    file_values: List[str] = []
    if args.servers_file:
        if not os.path.exists(args.servers_file):
            print(
                f"❌ Error: Servers file not found: {args.servers_file}",
                file=sys.stderr,
            )
            sys.exit(1)
        try:
            file_values = load_servers_file(args.servers_file)
        except OSError as e:
            print(
                f"❌ Error: Cannot read servers file {args.servers_file}: {e}",
                file=sys.stderr,
            )
            sys.exit(1)
        if not file_values:
            print(
                f"❌ Error: No server entries found in {args.servers_file} "
                "(blank lines and # comments are ignored)",
                file=sys.stderr,
            )
            sys.exit(1)
    try:
        args.server_specs = _merge_server_specs(args.server, file_values)
    except ValueError as e:
        print(f"❌ Error: {e}", file=sys.stderr)
        sys.exit(1)

    if args.ssh_user is not None:
        if not args.server_specs:
            print(
                "❌ Error: --ssh-user requires at least one custom server target "
                "(--server or --servers-file)",
                file=sys.stderr,
            )
            sys.exit(1)
        if not args.ssh_user.strip() or re.search(r"\s", args.ssh_user):
            print(
                f"❌ Error: Invalid --ssh-user value: {args.ssh_user!r} "
                "(must be a single word without whitespace)",
                file=sys.stderr,
            )
            sys.exit(1)

    if args.no_validate and args.server_specs:
        print(
            "❌ Error: Cannot use both --server/--servers-file and --no-validate",
            file=sys.stderr,
        )
        sys.exit(1)

    # Validate repository discovery arguments
    if args.discovery or args.smart_wordlist:
        total_targets = (len(args.validate) if args.validate else 0) + len(
            args.server_specs
        )
        if args.validate and args.validate[0] == ALL_KEYWORD:
            print(
                "❌ Error: Repository discovery requires exactly one concrete server "
                "specified with --validate (not 'all')",
                file=sys.stderr,
            )
            sys.exit(1)
        if total_targets != 1:
            print(
                "❌ Error: Repository discovery requires exactly one target — "
                "either one --validate provider, or exactly one custom server "
                "via --server/--servers-file",
                file=sys.stderr,
            )
            sys.exit(1)
        if args.discovery and not os.path.exists(args.discovery):
            print(
                f"❌ Error: Discovery file not found: {args.discovery}", file=sys.stderr
            )
            sys.exit(1)

    # Validate custom-org options: they only apply to repository discovery.
    if (args.org or args.no_org_discovery) and not (
        args.discovery or args.smart_wordlist
    ):
        print(
            "❌ Error: --org/--no-org-discovery only apply to repository discovery "
            "and require --discovery or --smart-wordlist",
            file=sys.stderr,
        )
        sys.exit(1)

    if args.no_org_discovery and not args.org:
        print(
            "❌ Error: --no-org-discovery requires at least one --org value",
            file=sys.stderr,
        )
        sys.exit(1)

    if args.github_user is not None:
        if args.no_validate:
            print(
                "❌ Error: --github-user requires GitHub validation "
                "(cannot be used with --no-validate)",
                file=sys.stderr,
            )
            sys.exit(1)
        if not re.fullmatch(
            r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?", args.github_user
        ):
            print(
                f"❌ Error: Invalid --github-user value: {args.github_user!r} "
                "(GitHub logins are 1-39 alphanumeric/hyphen characters)",
                file=sys.stderr,
            )
            sys.exit(1)

    # Validate argument combinations
    if args.validate is not None and args.no_validate:
        print("❌ Error: Cannot use both --validate and --no-validate", file=sys.stderr)
        sys.exit(1)


def _discover_key_files(directory: Path) -> List[Path]:
    """
    Enumerate candidate private-key files in a directory (PLAN 8.3).

    Skips directories, dotfiles and ``*.pub`` public keys; everything else
    is included — per-key error isolation handles non-key files gracefully.
    """
    return sorted(
        p
        for p in directory.iterdir()
        if p.is_file() and not p.name.startswith(".") and not p.name.endswith(".pub")
    )


async def run_batch(args: Any) -> int:
    """
    Batch mode (PLAN 8.3): analyze every key file in ``args.input_file``
    (a directory), one full analysis+validation run per key.

    Per-key runs are sequential (each key's own provider validations still
    run concurrently) so human-readable output stays readable; errors are
    isolated per key. The combined ``--json`` document carries every
    per-key result; ``--csv`` appends one row per key as usual.

    Exit-code aggregation: the highest-severity per-key code wins
    (4 > 3 > 2 > 1 > 0) — a batch is exit 0 only when every key is.
    """
    input_dir = Path(args.input_file)
    if args.json == "-":
        # Per-key human output would pollute stdout (fresh-eyes finding).
        print(
            "❌ Error: batch mode requires --json to write to a FILE "
            "(stdout batches include per-key human output)",
            file=sys.stderr,
        )
        return 1
    key_files = _discover_key_files(input_dir)
    if not key_files:
        print(
            f"❌ Error: no key files found in directory: {input_dir}", file=sys.stderr
        )
        return 1

    results: List[Dict[str, Any]] = []
    codes: List[int] = []
    for key_file in key_files:
        per_args = copy.copy(args)
        per_args.input_file = str(key_file)
        per_args.json = None  # combined document written below
        sink: List[Dict[str, Any]] = []
        try:
            code = await run_analysis(per_args, doc_sink=sink)
        except SystemExit as e:
            # Per-key error isolation: print_error exits the process for
            # single-key runs; in a batch it marks just this key failed.
            code = e.code if isinstance(e.code, int) else 1
            results.append(
                {
                    "file": key_file.name,
                    "exit_code": code,
                    "result": {"error": "analysis failed"},
                }
            )
            codes.append(code)
            continue
        except Exception as e:
            # Per-key error isolation: one bad file never aborts the batch.
            code = 1
            results.append(
                {
                    "file": key_file.name,
                    "exit_code": 1,
                    "result": {"error": str(e)},
                }
            )
            codes.append(1)
            continue
        doc = sink[0] if sink else {}
        results.append({"file": key_file.name, "exit_code": code, "result": doc})
        codes.append(code)

    counts: Dict[str, int] = {}
    for code in codes:
        counts[str(code)] = counts.get(str(code), 0) + 1

    combined = {
        "schema_version": 1,
        "batch": True,
        "keychecker_version": __version__,
        "input": str(input_dir),
        "summary": {"total": len(results), "exit_codes": counts},
        "results": results,
    }
    if args.json:
        _write_json_output(args.json, combined)

    for severity in (4, 3, 2, 1):
        if severity in codes:
            return severity
    return 0


def main() -> int:
    """Main entry point."""
    parser = create_parser()
    args = parser.parse_args()

    # If no key file is specified, show help
    if not args.key_file and not args.input:
        parser.print_help()
        return 0

    # Validate arguments
    validate_args(args)

    # Batch mode (PLAN 8.3): a directory input runs every key file in it
    if os.path.isdir(args.input_file):
        if args.discovery or args.smart_wordlist:
            print(
                "❌ Error: batch (directory) mode does not support "
                "--discovery/--smart-wordlist",
                file=sys.stderr,
            )
            return 1
        try:
            return asyncio.run(run_batch(args))
        except KeyboardInterrupt:
            print("\n❌ Interrupted by user", file=sys.stderr)
            return 1

    # Run the analysis
    try:
        return asyncio.run(run_analysis(args))
    except KeyboardInterrupt:
        print("\n❌ Interrupted by user", file=sys.stderr)
        return 1
    except Exception as e:
        print(f"❌ Fatal error: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
