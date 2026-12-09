"""
Tests for custom server support (--server / --servers-file / --ssh-user,
issue #63).

All tests are hermetic: provider network calls are replaced with fakes, and
no test performs a real SSH connection.
"""

import asyncio
import json
import shlex
from typing import Any, Dict, List

import pytest

from keychecker import cli
from keychecker.cli import (
    _merge_server_specs,
    _parse_server_spec,
    create_parser,
    load_servers_file,
    validate_args,
)
from keychecker.core.server_validator import CUSTOM_PROVIDER_TYPES, ServerValidator
from keychecker.plugins.base import (
    BaseGitProvider,
    ServerConfig,
    custom_server_display_name,
)
from keychecker.plugins.gitea import GiteaSelfHostedProvider
from keychecker.plugins.generic import GenericSSHProvider
from keychecker.plugins.gitlab import GitLabSelfHostedProvider
from keychecker.plugins.github import GitHubEnterpriseProvider


class TestParseServerSpec:
    """The [TYPE@]HOST[:PORT] grammar."""

    def test_bare_host_defaults_to_auto_detected_type(self):
        # PLAN 6.4: a bare host (no TYPE@) is auto-detected from the SSH
        # banner during the run; at parse time it carries "auto".
        assert _parse_server_spec("git.corp.com") == {
            "type": "auto",
            "hostname": "git.corp.com",
            "port": 22,
        }

    def test_type_and_port(self):
        assert _parse_server_spec("gitlab@git.corp.com:2222") == {
            "type": "gitlab",
            "hostname": "git.corp.com",
            "port": 2222,
        }

    def test_type_case_insensitive(self):
        assert _parse_server_spec("GITEA@git.dev.net")["type"] == "gitea"

    def test_host_lowercased(self):
        # Hostnames are case-insensitive; canonicalize for registry lookups.
        assert _parse_server_spec("git.CORP.Com")["hostname"] == "git.corp.com"

    def test_ip_allowed(self):
        assert _parse_server_spec("10.0.0.15")["hostname"] == "10.0.0.15"

    @pytest.mark.parametrize(
        "spec",
        [
            "",
            "   ",
            "@host",
            "@",
            "type@",
            "host:",
            "host:abc",
            "host:0",
            "host:99999",
            "host:22:33",
            "a b",
            "a/b",
            "x@y@z",
            "foo@host",  # unknown type
        ],
    )
    def test_invalid_specs_rejected(self, spec):
        with pytest.raises(ValueError):
            _parse_server_spec(spec)


class TestMergeServerSpecs:
    """Merging CLI values and file entries, with dedupe."""

    def test_cli_comma_separated_and_order(self):
        specs = _merge_server_specs(["gitlab@a:2222, gitea@b"], [])
        assert [s["type"] for s in specs] == ["gitlab", "gitea"]

    def test_file_comments_and_blanks_skipped(self):
        file_lines = [
            "# reviewed 2026-12",
            "",
            "gitea@c.dev.net",
            "   # disabled: gitea@c2.dev.net",
        ]
        specs = _merge_server_specs([], file_lines)
        assert specs == [{"type": "gitea", "hostname": "c.dev.net", "port": 22}]

    def test_trailing_inline_comments_stripped(self):
        specs = _merge_server_specs([], ["gitlab@a.com:2222 # main corp"])
        assert specs == [{"type": "gitlab", "hostname": "a.com", "port": 2222}]

    def test_dedupe_first_wins_across_sources(self):
        specs = _merge_server_specs(
            ["gitlab@git.corp.com:2222"],
            ["gitlab@git.corp.com:2222", "generic@git.corp.com"],
        )
        assert len(specs) == 2
        assert specs[0]["type"] == "gitlab"
        assert specs[1]["type"] == "generic"

    def test_same_host_different_type_distinct(self):
        specs = _merge_server_specs([], ["gitlab@h.com", "gitea@h.com"])
        assert len(specs) == 2

    def test_invalid_spec_raises(self):
        with pytest.raises(ValueError):
            _merge_server_specs(["bad spec with spaces"], [])


class TestLoadServersFile:
    """The --servers-file reader."""

    def test_single_and_multi_line(self, tmp_path):
        f = tmp_path / "servers.txt"
        f.write_text("gitlab@a.com:2222\ngitea@b.com\n")
        assert load_servers_file(str(f)) == ["gitlab@a.com:2222", "gitea@b.com"]

    def test_crlf_and_whitespace_stripped(self, tmp_path):
        f = tmp_path / "servers.txt"
        f.write_bytes(b"gitlab@a.com\r\n  gitea@b.com  \r\n")
        assert load_servers_file(str(f)) == ["gitlab@a.com", "gitea@b.com"]

    def test_comments_and_blank_lines_skipped(self, tmp_path):
        f = tmp_path / "servers.txt"
        f.write_text("# main corp server\n\ngitlab@a.com\n\n#gitflic@z.com\n")
        assert load_servers_file(str(f)) == ["gitlab@a.com"]

    def test_trailing_inline_comment_stripped(self, tmp_path):
        f = tmp_path / "servers.txt"
        f.write_text("gitlab@a.com:2222 # main corp\n")
        assert load_servers_file(str(f)) == ["gitlab@a.com:2222"]

    def test_empty_file_returns_empty_list(self, tmp_path):
        f = tmp_path / "servers.txt"
        f.write_text("\n# only a comment\n")
        assert load_servers_file(str(f)) == []

    def test_missing_file_raises(self, tmp_path):
        with pytest.raises(OSError):
            load_servers_file(str(tmp_path / "nope.txt"))


class TestTypeTablesConsistent:
    """cli.CUSTOM_SERVER_TYPES and server_validator.CUSTOM_PROVIDER_TYPES."""

    def test_tables_stay_in_lockstep(self):
        assert set(cli.CUSTOM_SERVER_TYPES) == set(CUSTOM_PROVIDER_TYPES)

    def test_unknown_type_raises_friendly_error(self):
        validator = ServerValidator(show_progress=False)
        with pytest.raises(ValueError, match="unknown server type"):
            validator.add_custom_servers(
                [{"type": "nonexistent-type", "hostname": "h.com", "port": 22}]
            )


class TestRegistrySingleSourceOfTruth:
    """PLAN 4.1: cli lists and ServerValidator derive from the registry."""

    def test_cli_all_providers_is_registry_order(self):
        from keychecker.plugins.registry import PROVIDER_NAMES

        assert cli.ALL_PROVIDERS == PROVIDER_NAMES

    def test_cli_defaults_are_registry_defaults(self):
        from keychecker.plugins.registry import DEFAULT_PROVIDER_NAMES

        assert cli.DEFAULT_PROVIDERS == DEFAULT_PROVIDER_NAMES

    def test_validator_dict_matches_registry_exactly(self):
        from keychecker.plugins.registry import provider_classes

        validator = ServerValidator(show_progress=False)
        assert set(validator.providers.keys()) == set(provider_classes().keys())
        for name, cls in provider_classes().items():
            assert type(validator.providers[name]) is cls

    def test_every_all_provider_is_a_real_validate_choice(self):
        parser = create_parser()
        for name in cli.ALL_PROVIDERS:
            args = parser.parse_args(["key", "--validate", name])
            assert args.validate == [name]

    def test_registry_names_are_unique(self):
        from keychecker.plugins.registry import PROVIDER_NAMES

        assert len(PROVIDER_NAMES) == len(set(PROVIDER_NAMES))


class TestDisplayName:
    """Collision-safe registry names."""

    def test_format(self):
        assert custom_server_display_name("gitlab", "git.corp.com") == (
            "gitlab-git.corp.com"
        )

    def test_non_default_port_appended(self):
        assert custom_server_display_name("gitea", "h.net", 2222) == "gitea-h.net:2222"

    def test_never_collides_with_builtin_names(self):
        # Built-in provider names contain no dashes; custom names always do.
        for builtin in ["gitlab", "gitea", "github", "generic"]:
            assert "-" not in builtin
            name = custom_server_display_name(builtin, "x.com")
            assert name != builtin


class FakeCustomProvider(BaseGitProvider):
    """Stand-in for any custom-server provider; never touches the network."""

    def __init__(
        self,
        hostname: str,
        port: int = 22,
        username: str = "git",
        timeout: int = 5,
        concurrency: int = 10,
        show_progress: bool = True,
    ):
        config = ServerConfig(
            name=custom_server_display_name("generic", hostname, port),
            hostname=hostname,
            port=port,
            username=username,
        )
        super().__init__(config, timeout, concurrency, show_progress)

    async def validate_key(self, private_key_path: str) -> Dict[str, Any]:
        return {
            "reachable": True,
            "authenticated": True,
            "username": "alice",
            "banner": "Hi alice!",
            "error": None,
        }

    async def identify_user(self, private_key_path: str) -> Any:
        return "alice"

    async def discover_organizations(
        self, private_key_path: str, username: str
    ) -> List[str]:
        return []

    async def test_repository_access(
        self, private_key_path: str, owner: str, repo_name: str
    ) -> bool:
        return False


class TestAddCustomServers:
    """ServerValidator.add_custom_servers wiring."""

    def test_providers_registered_per_type(self):
        validator = ServerValidator(show_progress=False)
        specs = [
            {"type": "gitlab", "hostname": "git.corp.com", "port": 2222},
            {"type": "gitea", "hostname": "g.dev.net", "port": 22},
            {"type": "github", "hostname": "gh.corp.com", "port": 22},
            {"type": "generic", "hostname": "box.corp.com", "port": 2200},
        ]
        names = validator.add_custom_servers(specs, ssh_user="code")

        assert names == [
            "gitlab-git.corp.com:2222",
            "gitea-g.dev.net",
            "github-gh.corp.com",
            "generic-box.corp.com:2200",
        ]
        assert isinstance(
            validator.providers["gitlab-git.corp.com:2222"], GitLabSelfHostedProvider
        )
        assert isinstance(
            validator.providers["gitea-g.dev.net"], GiteaSelfHostedProvider
        )
        assert isinstance(
            validator.providers["github-gh.corp.com"], GitHubEnterpriseProvider
        )
        assert isinstance(
            validator.providers["generic-box.corp.com:2200"], GenericSSHProvider
        )

        # ssh_user and port flow into every custom ServerConfig.
        for spec, name in zip(specs, names):
            cfg = validator.providers[name].config
            assert cfg.username == "code"
            assert cfg.port == spec["port"]
            assert cfg.hostname == spec["hostname"]

    def test_default_ssh_user_is_git(self):
        validator = ServerValidator(show_progress=False)
        names = validator.add_custom_servers(
            [{"type": "generic", "hostname": "h.com", "port": 22}]
        )
        assert validator.providers[names[0]].config.username == "git"

    def test_builtin_providers_not_clobbered(self):
        validator = ServerValidator(show_progress=False)
        from keychecker.plugins.gitlab import GitLabProvider

        validator.add_custom_servers(
            [{"type": "gitlab", "hostname": "gitlab.com", "port": 22}]
        )
        assert isinstance(validator.providers["gitlab"], GitLabProvider)
        assert isinstance(
            validator.providers["gitlab-gitlab.com"], GitLabSelfHostedProvider
        )


class TestGenericSSHProvider:
    """Generic banner/exit-code decision tree (SSH calls faked)."""

    def _provider(self):
        return GenericSSHProvider("box.corp.com", port=2222, username="code")

    @staticmethod
    def _fake_ssh(exit_code, output):
        # Attached as an instance attribute, so the fake is called as a
        # plain function (no self) with (private_key_path, command=None).
        async def fake(private_key_path, command=None):
            return exit_code, "", output

        return fake

    async def test_greeting_banner_authenticated(self, monkeypatch):
        p = self._provider()
        monkeypatch.setattr(
            p,
            "_run_ssh_command",
            self._fake_ssh(1, "Hi alice! You've successfully authenticated."),
        )
        result = await p.validate_key("key")
        assert result["reachable"] is True
        assert result["authenticated"] is True
        assert result["username"] == "alice"

    async def test_exit_zero_without_banner(self, monkeypatch):
        p = self._provider()
        monkeypatch.setattr(p, "_run_ssh_command", self._fake_ssh(0, ""))
        result = await p.validate_key("key")
        assert result["authenticated"] is True

    async def test_permission_denied(self, monkeypatch):
        p = self._provider()
        monkeypatch.setattr(
            p,
            "_run_ssh_command",
            self._fake_ssh(255, "Permission denied (publickey)."),
        )
        result = await p.validate_key("key")
        assert result["reachable"] is True
        assert result["authenticated"] is False
        assert "not authorized" in result["error"]

    async def test_connection_refused_unreachable(self, monkeypatch):
        p = self._provider()
        monkeypatch.setattr(
            p,
            "_run_ssh_command",
            self._fake_ssh(
                255, "ssh: connect to host box port 2222: Connection refused"
            ),
        )
        result = await p.validate_key("key")
        assert result["reachable"] is False

    async def test_unrecognized_response(self, monkeypatch):
        p = self._provider()
        monkeypatch.setattr(p, "_run_ssh_command", self._fake_ssh(255, "blah"))
        result = await p.validate_key("key")
        assert result["authenticated"] is False
        assert "unrecognized" in result["error"]

    async def test_ssh_command_uses_config(self, monkeypatch):
        # The login user, port and host must come from ServerConfig.
        p = self._provider()
        captured: Dict[str, Any] = {}

        async def fake_exec(*cmd, **kwargs):
            captured["cmd"] = list(cmd)

            class FakeProc:
                returncode = 0

                async def communicate(self):
                    return b"", b""

            return FakeProc()

        monkeypatch.setattr("asyncio.create_subprocess_exec", fake_exec)
        await p.validate_key("key")
        assert "code@box.corp.com" in captured["cmd"]
        assert "-p" in captured["cmd"]
        assert "2222" in captured["cmd"]

    async def test_git_ls_remote_quotes_key_path(self, monkeypatch, tmp_path):
        # Regression (plan 1.1): key paths with spaces or shell
        # metacharacters used to be interpolated unquoted into the
        # GIT_SSH_COMMAND shell string, breaking repository discovery (or
        # repurposing the ssh command). The path must survive quoting so
        # shlex.split recovers it as the single argument after -i.
        p = self._provider()
        captured: Dict[str, Any] = {}

        async def fake_exec(*cmd, **kwargs):
            captured["env"] = kwargs.get("env")

            class FakeProc:
                returncode = 0

                async def communicate(self):
                    return b"", b""

            return FakeProc()

        monkeypatch.setattr("asyncio.create_subprocess_exec", fake_exec)

        # Hostile path components are built under tmp_path (no /tmp
        # literals — keeps bandit B108 quiet); the file is never opened.
        tricky_paths = [
            str(tmp_path / "key dir" / "my key.pem"),  # spaces
            str(tmp_path / "weird;rm -rf" / "path"),  # shell metacharacters
            str(tmp_path / "$(id)" / "key"),  # command substitution
        ]
        for key_path in tricky_paths:
            ok = await p._run_git_ls_remote(key_path, "git@box.corp.com:org/repo.git")
            assert ok is True
            ssh_cmd = captured["env"]["GIT_SSH_COMMAND"]
            argv = shlex.split(ssh_cmd)
            assert argv[argv.index("-i") + 1] == key_path
            # Same host-key posture as the direct-ssh path: accept but do
            # not persist (keeps the user's real known_hosts untouched).
            assert "UserKnownHostsFile=/dev/null" in ssh_cmd


class TestSelfHostedProviders:
    """GitLab/Gitea self-hosted and GitHub Enterprise specifics."""

    async def test_gitea_selfhosted_greeting(self, monkeypatch):
        p = GiteaSelfHostedProvider("g.dev.net", username="git")

        async def fake(private_key_path, command=None):
            return 1, "", "Hi there, bob! You've successfully authenticated..."

        monkeypatch.setattr(p, "_run_ssh_command", fake)
        result = await p.validate_key("key")
        assert result["authenticated"] is True
        assert result["username"] == "bob"

    async def test_gitlab_selfhosted_denied_first(self, monkeypatch):
        # A banner mentioning "gitlab" must NOT win over an explicit denial.
        p = GitLabSelfHostedProvider("git.corp.com")

        async def fake(private_key_path, command=None):
            return 255, "", "Permission denied for gitlab user 'deploy'."

        monkeypatch.setattr(p, "_run_ssh_command", fake)
        result = await p.validate_key("key")
        assert result["authenticated"] is False
        assert result["error"] is not None

    async def test_gitlab_selfhosted_welcome_pattern(self, monkeypatch):
        p = GitLabSelfHostedProvider("git.corp.com")

        async def fake(private_key_path, command=None):
            return 0, "", "Welcome to GitLab, @carol!"

        monkeypatch.setattr(p, "_run_ssh_command", fake)
        result = await p.validate_key("key")
        assert result["authenticated"] is True
        assert result["username"] == "carol"

    def test_ghe_discovery_is_ssh_only(self):
        p = GitHubEnterpriseProvider("gh.corp.com")
        # api_base_url must never point at github.com for a custom host.
        assert p.api_base_url == "https://gh.corp.com"
        assert p.api_base_url != "https://api.github.com"
        assert p.api_token is None

    async def test_ghe_org_discovery_manual_only(self):
        p = GitHubEnterpriseProvider("gh.corp.com")
        assert await p.discover_organizations("key", "alice") == []

    async def test_ghe_repo_access_uses_instance_host(self, monkeypatch):
        p = GitHubEnterpriseProvider("gh.corp.com")
        captured: Dict[str, Any] = {}

        async def fake_ls(self, private_key_path, repo_url):
            captured["url"] = repo_url
            return True

        monkeypatch.setattr(GitHubEnterpriseProvider, "_run_git_ls_remote", fake_ls)
        assert await p.test_repository_access("key", "acme", "proj") is True
        assert captured["url"] == "git@gh.corp.com:acme/proj.git"

    async def test_ghe_never_touches_aiohttp(self, monkeypatch):
        # Behavioral guard: even with the aiohttp session constructor rigged
        # to explode, GHE org discovery must work (SSH-only, manual orgs).
        import keychecker.plugins.github as gh_module

        p = GitHubEnterpriseProvider("gh.corp.com")

        class BoomSession:
            def __init__(self, *args, **kwargs):
                raise AssertionError("aiohttp session created in GHE path")

        monkeypatch.setattr(gh_module.aiohttp, "ClientSession", BoomSession)

        async def fake(private_key_path, command=None):
            return 1, "", "Hi dave! You've successfully authenticated."

        monkeypatch.setattr(p, "_run_ssh_command", fake)
        info = await p.discover_organizations_only("key", ["acme"])
        assert info["organizations"] == ["acme"]
        assert info["username"] == "dave"


class TestRepoUrlPortHandling:
    """Non-default ports must reach git ls-remote (regression: scp-style
    URLs cannot carry a port, so port 2222 previously hit port 22)."""

    def test_scp_style_for_default_port(self):
        cfg = ServerConfig(name="x", hostname="h.com", port=22, username="git")
        from keychecker.plugins.base import build_repo_url

        assert build_repo_url(cfg, "acme", "proj") == "git@h.com:acme/proj.git"

    def test_ssh_url_for_custom_port(self):
        cfg = ServerConfig(name="x", hostname="h.com", port=2222, username="code")
        from keychecker.plugins.base import build_repo_url

        assert (
            build_repo_url(cfg, "acme", "proj") == "ssh://code@h.com:2222/acme/proj.git"
        )

    async def test_generic_custom_port_reaches_ls_remote(self, monkeypatch):
        p = GenericSSHProvider("h.com", port=2222, username="code")
        captured: Dict[str, Any] = {}

        async def fake_ls(self, private_key_path, repo_url):
            captured["url"] = repo_url
            return True

        monkeypatch.setattr(GenericSSHProvider, "_run_git_ls_remote", fake_ls)
        await p.test_repository_access("key", "acme", "proj")
        assert captured["url"] == "ssh://code@h.com:2222/acme/proj.git"


class TestValidateArgsCustomRules:
    """Argument-combination rules for the new flags."""

    @pytest.fixture(autouse=True)
    def _key(self, ed25519_key_file):
        # Inject the generated-key path; callers below don't need fixtures.
        self.key_path = ed25519_key_file

    def _args(self, tmp_path, *extra):
        parser = create_parser()
        argv = [self.key_path, *extra]
        args = parser.parse_args(argv)
        return args

    def _expect_exit(self, tmp_path, *extra):
        args = self._args(tmp_path, *extra)
        with pytest.raises(SystemExit) as exc:
            validate_args(args)
        assert exc.value.code == 1

    def test_server_conflicts_with_no_validate(self, tmp_path):
        self._expect_exit(tmp_path, "--server", "generic@h.com", "--no-validate")

    def test_servers_file_conflicts_with_no_validate(self, tmp_path):
        f = tmp_path / "s.txt"
        f.write_text("generic@h.com\n")
        self._expect_exit(tmp_path, "--servers-file", str(f), "--no-validate")

    def test_ssh_user_requires_targets(self, tmp_path):
        self._expect_exit(tmp_path, "--ssh-user", "code")

    def test_ssh_user_default_does_not_require_targets(self, tmp_path):
        args = self._args(tmp_path)
        validate_args(args)  # must not raise

    def test_explicit_ssh_user_git_requires_targets(self, tmp_path):
        # Even the explicit default needs a custom target to apply to.
        self._expect_exit(tmp_path, "--ssh-user", "git")

    def test_ssh_user_rejects_whitespace(self, tmp_path):
        self._expect_exit(
            tmp_path, "--server", "generic@h.com", "--ssh-user", "two words"
        )

    def test_servers_file_directory_clean_error(self, tmp_path):
        # A directory path must produce a clean ❌ exit, not a traceback.
        self._expect_exit(tmp_path, "--servers-file", str(tmp_path))

    def test_missing_servers_file(self, tmp_path):
        self._expect_exit(tmp_path, "--servers-file", str(tmp_path / "nope.txt"))

    def test_empty_servers_file(self, tmp_path):
        f = tmp_path / "s.txt"
        f.write_text("# nothing here\n\n")
        self._expect_exit(tmp_path, "--servers-file", str(f))

    def test_invalid_server_spec_exits(self, tmp_path):
        self._expect_exit(tmp_path, "--server", "weird host name")

    def test_specs_attached_to_args(self, tmp_path):
        f = tmp_path / "s.txt"
        f.write_text("gitea@g.dev.net\n")
        args = self._args(
            tmp_path,
            "--server",
            "gitlab@git.corp.com:2222",
            "--servers-file",
            str(f),
        )
        validate_args(args)
        assert args.server_specs == [
            {"type": "gitlab", "hostname": "git.corp.com", "port": 2222},
            {"type": "gitea", "hostname": "g.dev.net", "port": 22},
        ]

    def test_discovery_requires_single_target(self, tmp_path):
        disco = tmp_path / "repos.txt"
        disco.write_text("repo1\n")
        self._expect_exit(
            tmp_path,
            "--server",
            "generic@a.com",
            "--server",
            "generic@b.com",
            "--discovery",
            str(disco),
        )

    def test_discovery_rejects_validate_plus_custom(self, tmp_path):
        disco = tmp_path / "repos.txt"
        disco.write_text("repo1\n")
        self._expect_exit(
            tmp_path,
            "--validate",
            "github",
            "--server",
            "generic@a.com",
            "--discovery",
            str(disco),
        )

    def test_discovery_accepts_single_custom_target(self, tmp_path):
        disco = tmp_path / "repos.txt"
        disco.write_text("repo1\n")
        args = self._args(
            tmp_path, "--server", "generic@a.com", "--discovery", str(disco)
        )
        validate_args(args)  # must not raise
        assert args.server_specs[0]["hostname"] == "a.com"

    def test_discovery_accepts_single_builtin_target(self, tmp_path):
        disco = tmp_path / "repos.txt"
        disco.write_text("repo1\n")
        args = self._args(tmp_path, "--validate", "github", "--discovery", str(disco))
        validate_args(args)  # pre-existing behavior intact


class TestEndToEndCustomServer:
    """Full CLI run: custom target validated, results in JSON and CSV."""

    @pytest.fixture(autouse=True)
    def _key(self, ed25519_key_file):
        self.key_path = ed25519_key_file

    def test_json_contains_custom_results(self, tmp_path, monkeypatch):

        monkeypatch.setattr(
            "keychecker.core.server_validator.CUSTOM_PROVIDER_TYPES",
            {"generic": FakeCustomProvider},
        )
        out = tmp_path / "summary.json"
        monkeypatch.setattr(
            "sys.argv",
            [
                "keychecker",
                self.key_path,
                "--server",
                "generic@fakehost.internal",
                "--ssh-user",
                "code",
                "--json",
                str(out),
                "--no-banner",
            ],
        )
        exit_code = cli.main()
        assert exit_code == 0

        doc = json.loads(out.read_text())
        assert set(doc["validation"].keys()) == {"generic-fakehost.internal"}
        entry = doc["validation"]["generic-fakehost.internal"]
        assert entry["authenticated"] is True
        assert entry["username"] == "alice"

    def test_csv_row_uses_display_name(self, tmp_path, monkeypatch):
        import csv as csv_mod

        monkeypatch.setattr(
            "keychecker.core.server_validator.CUSTOM_PROVIDER_TYPES",
            {"generic": FakeCustomProvider},
        )
        out = tmp_path / "summary.json"
        csv_out = tmp_path / "results.csv"
        monkeypatch.setattr(
            "sys.argv",
            [
                "keychecker",
                self.key_path,
                "--server",
                "generic@fakehost.internal",
                "--csv",
                str(csv_out),
                "--json",
                str(out),
                "--no-banner",
            ],
        )
        assert cli.main() == 0

        with open(csv_out, newline="") as f:
            rows = list(csv_mod.reader(f))
        assert rows[0][:2] == [self.key_path, rows[0][1]]  # path + fingerprint
        assert "generic-fakehost.internal:alice" in rows[0]

    @staticmethod
    def _patch_validator(monkeypatch, builtin: Dict[str, BaseGitProvider]):
        """Inject fake built-in providers after ServerValidator init."""
        original_init = ServerValidator.__init__

        def patched_init(self, *args: Any, **kwargs: Any) -> None:
            original_init(self, *args, **kwargs)
            self.providers.update(builtin)

        monkeypatch.setattr(ServerValidator, "__init__", patched_init)

    def test_validate_and_server_combine(self, tmp_path, monkeypatch):
        """--validate X --server Y runs BOTH (review finding: uncovered branch)."""
        fake_github = FakeCustomProvider("github.com")
        fake_github.config.name = "github"
        self._patch_validator(monkeypatch, {"github": fake_github})
        monkeypatch.setattr(
            "keychecker.core.server_validator.CUSTOM_PROVIDER_TYPES",
            {"generic": FakeCustomProvider},
        )
        out = tmp_path / "summary.json"
        monkeypatch.setattr(
            "sys.argv",
            [
                "keychecker",
                self.key_path,
                "--validate",
                "github",
                "--server",
                "generic@fakehost.internal",
                "--json",
                str(out),
                "--no-banner",
            ],
        )
        assert cli.main() == 0

        doc = json.loads(out.read_text())
        assert set(doc["validation"].keys()) == {"github", "generic-fakehost.internal"}

    def test_discovery_runs_against_custom_target(self, tmp_path, monkeypatch):
        """Full discovery flow on a single custom target (uncovered branch)."""
        monkeypatch.setattr(
            "keychecker.core.server_validator.CUSTOM_PROVIDER_TYPES",
            {"generic": FakeCustomProvider},
        )
        disco = tmp_path / "repos.txt"
        disco.write_text("secret-repo\n")
        out = tmp_path / "summary.json"
        monkeypatch.setattr(
            "sys.argv",
            [
                "keychecker",
                self.key_path,
                "--server",
                "generic@fakehost.internal",
                "--discovery",
                str(disco),
                "--org",
                "acme",
                "--json",
                str(out),
                "--no-banner",
            ],
        )
        # No accessible repos in the fake → exit code 3 (discovery ran, none
        # found); the JSON must show the custom server and the manual org.
        assert cli.main() == 3

        doc = json.loads(out.read_text())
        repo_doc = doc["repository_discovery"]
        assert repo_doc["server"] == "generic-fakehost.internal"
        assert "acme" in repo_doc["organizations"]
        org_doc = doc["organization_discovery"]
        assert "acme" in org_doc["organizations"]


class TestServerTypeAutoDetection:
    """PLAN 6.4: bare --server HOST probes the banner and classifies."""

    @pytest.mark.parametrize(
        "banner,expected",
        [
            ("Welcome to GitLab, @grace!", "gitlab"),
            ("Hi there, carla! You've successfully authenticated...", "gitea"),
            ("authenticated via ssh key.", "bitbucket"),
            ("Hi alice! You've successfully authenticated", "github"),
            ("", "generic"),
            ("some totally unrelated text", "generic"),
            ("Successfully authenticated as ivan via SSH", "generic"),
        ],
    )
    def test_classify(self, banner, expected):
        from keychecker.core.server_validator import detect_server_type

        assert detect_server_type(banner) == expected

    def test_auto_spec_resolves_to_detected_type(
        self, monkeypatch, tmp_path, ed25519_key_file
    ):
        """E2E: --server barehost.internal auto-detects gitea from banner."""
        import json as json_mod

        from keychecker import cli
        from keychecker.plugins.base import BaseGitProvider

        async def fake_ssh(self, private_key_path, command=None):
            return 0, "", "Hi there, carla! You've successfully authenticated..."

        monkeypatch.setattr(BaseGitProvider, "_run_ssh_command", fake_ssh)

        out = tmp_path / "summary.json"
        monkeypatch.setattr(
            "sys.argv",
            [
                "keychecker",
                ed25519_key_file,
                "--server",
                "barehost.internal",
                "--json",
                str(out),
                "--no-banner",
                "--no-progress",
            ],
        )
        assert cli.main() == 0
        doc = json_mod.loads(out.read_text())
        # display name carries the DETECTED type
        assert set(doc["validation"].keys()) == {"gitea-barehost.internal"}
        assert doc["validation"]["gitea-barehost.internal"]["username"] == "carla"

    def test_unreachable_auto_spec_falls_back_to_generic(
        self, monkeypatch, tmp_path, ed25519_key_file
    ):
        import json as json_mod

        from keychecker import cli
        from keychecker.plugins.base import BaseGitProvider

        async def fake_ssh(self, private_key_path, command=None):
            return 255, "", "ssh: connect to host x port 22: Connection refused"

        monkeypatch.setattr(BaseGitProvider, "_run_ssh_command", fake_ssh)
        out = tmp_path / "summary.json"
        monkeypatch.setattr(
            "sys.argv",
            [
                "keychecker",
                ed25519_key_file,
                "--server",
                "downhost.internal",
                "--json",
                str(out),
                "--no-banner",
                "--no-progress",
            ],
        )
        # all servers unreachable -> exit 2
        assert cli.main() == 2
        doc = json_mod.loads(out.read_text())
        assert set(doc["validation"].keys()) == {"generic-downhost.internal"}
        assert doc["validation"]["generic-downhost.internal"]["reachable"] is False


class TestUseSshConfig:
    """PLAN 6.8: --use-ssh-config drops -F /dev/null so ~/.ssh/config applies."""

    def _provider(self, use_ssh_config):
        from keychecker.plugins.generic import GenericSSHProvider

        provider = GenericSSHProvider("git.corp.com", username="code")
        provider.config.use_ssh_config = use_ssh_config
        return provider

    @staticmethod
    def _capture_exec(monkeypatch, provider):

        captured: Dict[str, Any] = {}

        async def fake_exec(*cmd, **kwargs):
            captured["cmd"] = list(cmd)
            captured["env"] = kwargs.get("env")

            class FakeProc:
                returncode = 0

                async def communicate(self):
                    return b"", b""

            return FakeProc()

        monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_exec)
        return captured

    def test_default_ignores_ssh_config(self, monkeypatch):
        provider = self._provider(use_ssh_config=False)
        captured = self._capture_exec(monkeypatch, provider)
        asyncio.run(provider._run_ssh_command("k"))
        assert "-F" in captured["cmd"]
        assert captured["cmd"][captured["cmd"].index("-F") + 1] == "/dev/null"

    def test_use_ssh_config_drops_devnull_flag(self, monkeypatch):
        provider = self._provider(use_ssh_config=True)
        captured = self._capture_exec(monkeypatch, provider)
        asyncio.run(provider._run_ssh_command("k"))
        assert "-F" not in captured["cmd"]

    def test_git_ls_remote_git_ssh_command_respects_flag(self, monkeypatch):
        import asyncio

        provider = self._provider(use_ssh_config=True)
        captured = self._capture_exec(monkeypatch, provider)
        asyncio.run(provider._run_git_ls_remote("k", "git@git.corp.com:acme/x.git"))
        ssh_cmd = captured["env"]["GIT_SSH_COMMAND"]
        assert "-F /dev/null" not in ssh_cmd
        # security posture unchanged
        assert "StrictHostKeyChecking=no" in ssh_cmd

    def test_validator_passes_flag_to_custom_providers(self, monkeypatch):
        validator = ServerValidator(show_progress=False)
        names = validator.add_custom_servers(
            [{"type": "generic", "hostname": "h.com", "port": 22}],
            ssh_user="git",
            use_ssh_config=True,
        )
        assert validator.providers[names[0]].config.use_ssh_config is True

    def test_validator_default_keeps_flag_off(self):
        validator = ServerValidator(show_progress=False)
        names = validator.add_custom_servers(
            [{"type": "generic", "hostname": "h.com", "port": 22}],
            ssh_user="git",
        )
        assert validator.providers[names[0]].config.use_ssh_config is False
