"""
Tests for CLI argument handling: `--validate all` expansion, `--csv`, the
repository-discovery guard against the 'all' keyword, and the
default-provider validation e2e path (PLAN 3.4).
"""

import csv
import json
from typing import Any, Dict

import pytest

from keychecker import cli
from keychecker.cli import (
    ALL_PROVIDERS,
    ALL_KEYWORD,
    DEFAULT_PROVIDERS,
    _append_csv_row,
    create_parser,
    validate_args,
)
from keychecker.plugins.base import BaseGitProvider, ServerConfig


class TestValidateAllChoice:
    """The parser accepts 'all' and the constants stay consistent."""

    def test_all_is_a_valid_choice(self):
        parser = create_parser()
        args = parser.parse_args(["key", "--validate", "all"])
        assert args.validate == [ALL_KEYWORD]

    def test_validate_before_key_file(self):
        # Regression: `--validate all <file>` must not swallow the key path.
        parser = create_parser()
        args = parser.parse_args(["--validate", "all", "./keys/id_ed25519"])
        assert args.validate == [ALL_KEYWORD]
        assert args.key_file == "./keys/id_ed25519"

    def test_comma_separated_providers(self):
        parser = create_parser()
        args = parser.parse_args(["key", "--validate", "github,gitlab"])
        assert args.validate == ["github", "gitlab"]

    def test_invalid_provider_rejected(self):
        parser = create_parser()
        with pytest.raises(SystemExit):
            parser.parse_args(["key", "--validate", "notaprovider"])

    def test_empty_validate_value_rejected(self):
        parser = create_parser()
        with pytest.raises(SystemExit):
            parser.parse_args(["key", "--validate", ""])

    def test_all_providers_contains_defaults(self):
        # Every default provider must be a real provider in the full set.
        assert set(DEFAULT_PROVIDERS).issubset(set(ALL_PROVIDERS))

    def test_all_keyword_not_a_provider(self):
        assert ALL_KEYWORD not in ALL_PROVIDERS


class TestCsvArg:
    """--csv is parsed and rows are appended correctly."""

    def test_csv_flag_parsed(self):
        parser = create_parser()
        args = parser.parse_args(["key", "--csv", "out.csv"])
        assert args.csv == "out.csv"

    def test_append_csv_row_creates_and_appends(self, tmp_path):
        target = tmp_path / "results.csv"
        _append_csv_row(str(target), ["id_a", "SHA256:1", "github:alice"])
        _append_csv_row(str(target), ["id_b", "SHA256:2", "N"])

        with open(target, newline="") as f:
            rows = list(csv.reader(f))

        assert rows == [
            ["id_a", "SHA256:1", "github:alice"],
            ["id_b", "SHA256:2", "N"],
        ]

    def test_append_csv_row_quotes_commas(self, tmp_path):
        # Values containing commas round-trip via the csv module.
        target = tmp_path / "results.csv"
        _append_csv_row(str(target), ["a,b", "SHA256:1", "N"])

        with open(target, newline="") as f:
            rows = list(csv.reader(f))

        assert rows == [["a,b", "SHA256:1", "N"]]


class TestDiscoveryGuard:
    """Repository discovery requires exactly one concrete provider."""

    def _args(self, tmp_path, validate):
        key = tmp_path / "key"
        key.write_text("dummy")
        disco = tmp_path / "repos.txt"
        disco.write_text("repo1\n")
        parser = create_parser()
        argv = [str(key), "--discovery", str(disco)]
        if validate is not None:
            argv += ["--validate", ",".join(validate)]
        return parser.parse_args(argv)

    def test_discovery_rejects_all_keyword(self, tmp_path):
        args = self._args(tmp_path, [ALL_KEYWORD])
        with pytest.raises(SystemExit) as exc:
            validate_args(args)
        assert exc.value.code == 1

    def test_discovery_rejects_multiple_servers(self, tmp_path):
        args = self._args(tmp_path, ["github", "gitlab"])
        with pytest.raises(SystemExit) as exc:
            validate_args(args)
        assert exc.value.code == 1

    def test_discovery_accepts_single_concrete_server(self, tmp_path):
        args = self._args(tmp_path, ["github"])
        # Should not raise.
        validate_args(args)
        assert args.validate == ["github"]


class TestServerExpansion:
    """`all` expands to the full provider list at run time."""

    def test_expansion_logic_matches_constants(self):
        # Mirror the expansion branch in run_analysis without running I/O.
        validate = [ALL_KEYWORD]
        if ALL_KEYWORD in validate:
            servers = list(cli.ALL_PROVIDERS)
        else:
            servers = validate
        assert servers == ALL_PROVIDERS
        assert len(servers) == 19


class _FakeBuiltinProvider(BaseGitProvider):
    """Stand-in for a built-in provider; never touches the network."""

    def __init__(self, name: str, result: Dict[str, Any]):
        config = ServerConfig(
            name=name, hostname=f"{name}.example.invalid", port=22, username="git"
        )
        super().__init__(config, timeout=5, concurrency=2, show_progress=False)
        self._result = result

    async def validate_key(self, private_key_path: str) -> Dict[str, Any]:
        return dict(self._result)

    async def identify_user(self, private_key_path: str) -> Any:
        return self._result.get("username")

    async def discover_organizations(self, private_key_path: str, username: str):
        return []

    async def test_repository_access(
        self, private_key_path: str, owner: str, repo_name: str
    ) -> bool:
        return False


class TestDefaultValidationPath:
    """PLAN 3.4: no --validate/--no-validate -> the six core providers run."""

    def _patch_validator(self, monkeypatch, providers: Dict[str, Any]):
        original_init = cli.ServerValidator.__init__

        def patched_init(self, *args: Any, **kwargs: Any) -> None:
            original_init(self, *args, **kwargs)
            self.providers.update(providers)

        monkeypatch.setattr(cli.ServerValidator, "__init__", patched_init)

    def test_default_run_validates_core_providers(
        self, tmp_path, monkeypatch, ed25519_key_file
    ):
        """Default invocation validates exactly DEFAULT_PROVIDERS (e2e)."""
        providers = {}
        for name in DEFAULT_PROVIDERS:
            providers[name] = _FakeBuiltinProvider(
                name,
                {
                    "reachable": True,
                    "authenticated": True,
                    "username": f"user_{name}",
                    "banner": "ok",
                    "error": None,
                },
            )
        self._patch_validator(monkeypatch, providers)

        out = tmp_path / "summary.json"
        monkeypatch.setattr(
            "sys.argv",
            [
                "keychecker",
                ed25519_key_file,
                "--json",
                str(out),
                "--no-banner",
                "--no-progress",
            ],
        )
        assert cli.main() == 0

        doc = json.loads(out.read_text())
        validated = doc["validation"]
        assert set(validated.keys()) == set(DEFAULT_PROVIDERS)
        for name in DEFAULT_PROVIDERS:
            assert validated[name]["authenticated"] is True
            assert validated[name]["username"] == f"user_{name}"

    def test_default_run_all_unreachable_exit_code_2(
        self, tmp_path, monkeypatch, ed25519_key_file
    ):
        """Every default server unreachable -> exit code 2."""
        providers = {
            name: _FakeBuiltinProvider(
                name,
                {
                    "reachable": False,
                    "authenticated": False,
                    "username": None,
                    "banner": "ssh: connect to host ...: Connection refused",
                    "error": "Connection failed - ssh:",
                },
            )
            for name in DEFAULT_PROVIDERS
        }
        self._patch_validator(monkeypatch, providers)

        out = tmp_path / "summary.json"
        monkeypatch.setattr(
            "sys.argv",
            [
                "keychecker",
                ed25519_key_file,
                "--json",
                str(out),
                "--no-banner",
                "--no-progress",
            ],
        )
        assert cli.main() == 2

    def test_flagged_key_exit_code_4_wins_over_unreachable_2(
        self, tmp_path, monkeypatch
    ):
        """A deprecated/insecure key takes exit 4 even when all servers are
        unreachable (which alone would exit 2) — the security finding is
        evaluated last in run_analysis and overwrites the run-outcome
        codes (see README exit-code precedence)."""
        import warnings as _warnings

        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric import dsa

        with _warnings.catch_warnings():
            _warnings.simplefilter("ignore")
            # Throwaway 1024-bit DSA key (ssh-dss is deprecated — that is
            # the point of this test); same pattern as test_key_analyzer.
            dsa_key = dsa.generate_private_key(key_size=1024)  # nosec B505 # nosemgrep: python.cryptography.security.insufficient-dsa-key-size.insufficient-dsa-key-size
            pem = dsa_key.private_bytes(
                encoding=serialization.Encoding.PEM,
                format=serialization.PrivateFormat.OpenSSH,
                encryption_algorithm=serialization.NoEncryption(),
            )
        key_file = tmp_path / "id_dsa_test"
        key_file.write_bytes(pem)
        key_file.chmod(0o600)

        # All default servers unreachable (would exit 2 on its own).
        providers = {
            name: _FakeBuiltinProvider(
                name,
                {
                    "reachable": False,
                    "authenticated": False,
                    "username": None,
                    "banner": "ssh: connect to host ...: Connection refused",
                    "error": "Connection failed - ssh:",
                },
            )
            for name in DEFAULT_PROVIDERS
        }
        self._patch_validator(monkeypatch, providers)

        out = tmp_path / "summary.json"
        monkeypatch.setattr(
            "sys.argv",
            [
                "keychecker",
                str(key_file),
                "--json",
                str(out),
                "--no-banner",
                "--no-progress",
            ],
        )
        assert cli.main() == 4

        doc = json.loads(out.read_text())
        assert doc["security"]["deprecated"] is True
        assert doc["key"]["type"] == "dsa"


class TestSmartWordlistE2E:
    """PLAN 6.3/6.7: --smart-wordlist resolves seed + generated candidates."""

    def _patch_validator(self, monkeypatch, providers):
        original_init = cli.ServerValidator.__init__

        def patched_init(self, *args: Any, **kwargs: Any) -> None:
            original_init(self, *args, **kwargs)
            self.providers.update(providers)

        monkeypatch.setattr(cli.ServerValidator, "__init__", patched_init)

    def test_smart_wordlist_run_resolves_and_reports(
        self, tmp_path, monkeypatch, ed25519_key_file
    ):
        from keychecker.wordlist import (
            SMART_SUFFIXES,
            load_wordlist_lines,
            DEFAULT_WORDLIST_PATH,
        )

        providers = {
            name: _FakeBuiltinProvider(
                name,
                {
                    "reachable": True,
                    "authenticated": True,
                    "username": f"user_{name}",
                    "banner": "ok",
                    "error": None,
                },
            )
            for name in DEFAULT_PROVIDERS
        }
        self._patch_validator(monkeypatch, providers)

        out = tmp_path / "summary.json"
        monkeypatch.setattr(
            "sys.argv",
            [
                "keychecker",
                ed25519_key_file,
                "--validate",
                "github",
                "--smart-wordlist",
                "--json",
                str(out),
                "--no-banner",
                "--no-progress",
            ],
        )
        # No accessible repositories in the fake -> exit 3 (discovery ran).
        assert cli.main() == 3

        doc = json.loads(out.read_text())
        repo = doc["repository_discovery"]
        seed_count = len(load_wordlist_lines(DEFAULT_WORDLIST_PATH))
        # username target x suffixes, appended to the bundled seed
        expected = seed_count + len(SMART_SUFFIXES)  # 1 discovered username
        assert repo["wordlist_size"] == expected
        assert repo["total_attempts"] == expected


class TestSmartWordlistValidation:
    """PLAN 6.3: --smart-wordlist obeys the exactly-one-target rule."""

    def test_smart_wordlist_without_any_target_fails(self, tmp_path):
        from keychecker.cli import create_parser, validate_args

        key = tmp_path / "k"
        key.write_text("x")
        args = create_parser().parse_args([str(key), "--smart-wordlist"])
        with pytest.raises(SystemExit) as exc:
            validate_args(args)
        assert exc.value.code == 1

    def test_smart_wordlist_with_no_validate_fails(self, tmp_path):
        from keychecker.cli import create_parser, validate_args

        key = tmp_path / "k"
        key.write_text("x")
        args = create_parser().parse_args(
            [str(key), "--no-validate", "--smart-wordlist"]
        )
        with pytest.raises(SystemExit) as exc:
            validate_args(args)
        assert exc.value.code == 1
