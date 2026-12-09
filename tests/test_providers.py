"""
Provider unit tests with faked SSH/HTTP interactions.

Hermetic — no test performs a real network connection. This file is the
Phase 3 safety net (PLAN): every provider's validate_key behavior and repo
URL construction is exercised with faked command execution before the
Phase 4 architecture refactor touches the shared code paths.

The PROVIDER_MATRIX / URL_MATRIX tables double as an executable inventory:
one row per built-in provider, asserting the banner contract and the
ls-remote URL shape each provider implements today.
"""

from typing import Any, Dict

import pytest

from keychecker.plugins.assembla import AssemblaProvider
from keychecker.plugins.azuredevops import AzureDevOpsProvider
from keychecker.plugins.bitbucket import BitbucketProvider
from keychecker.plugins.boltic import BolticProvider
from keychecker.plugins.codeberg import CodebergProvider
from keychecker.plugins.codeup import CodeupProvider
from keychecker.plugins.coding import CodingProvider
from keychecker.plugins.dataops import DataOpsProvider
from keychecker.plugins.framagit import FramagitProvider
from keychecker.plugins.gitflic import GitFlicProvider
from keychecker.plugins.gitverse import GitVerseProvider
from keychecker.plugins.gitea import GiteaProvider
from keychecker.plugins.gitee import GiteeProvider
from keychecker.plugins.github import GitHubEnterpriseProvider, GitHubProvider
from keychecker.plugins.huggingface import HuggingFaceProvider
from keychecker.plugins.launchpad import LaunchpadProvider
from keychecker.plugins.notabug import NotABugProvider
from keychecker.plugins.sourcehut import SourceHutProvider

DENIED_BANNER = "Permission denied (publickey)."
UNREACHABLE_BANNER = "ssh: connect to host example.invalid port 22: Connection refused"


def _fake_ssh(monkeypatch, provider, exit_code: int, banner: str) -> None:
    """Replace the provider's SSH runner with a canned response.

    Real `ssh -T` writes the auth banner to stderr; providers combine
    stdout+stderr, so the banner goes on stderr for realism.
    """

    async def fake_ssh(private_key_path, command=None):
        return exit_code, "", banner

    monkeypatch.setattr(provider, "_run_ssh_command", fake_ssh)


def _capture_ls(monkeypatch, provider_cls, provider):
    """Monkeypatch _run_git_ls_remote to capture the repo URL it is given."""
    captured: Dict[str, Any] = {}

    async def fake_ls(self, private_key_path, repo_url):
        captured["url"] = repo_url
        return True

    monkeypatch.setattr(provider_cls, "_run_git_ls_remote", fake_ls)
    return captured


# ---------------------------------------------------------------------------
# Banner-driven decision-tree matrix
# (provider_cls, success banner, expected username or None)
# Banners mirror the real-world shapes each provider's parser targets.
# ---------------------------------------------------------------------------
PROVIDER_MATRIX = [
    (BitbucketProvider, "authenticated via ssh key.", None),
    (
        CodebergProvider,
        "Hi there, carla! You've successfully authenticated...",
        "carla",
    ),
    (HuggingFaceProvider, "Hi dana, welcome to Hugging Face!", "dana"),
    (AssemblaProvider, "Hi erin! You've successfully authenticated.", "erin"),
    (BolticProvider, "Hi frank! You've successfully authenticated.", "frank"),
    (DataOpsProvider, "Hi gina! You've successfully authenticated.", "gina"),
    (FramagitProvider, "Welcome to GitLab, @grace!", "grace"),
    (GitVerseProvider, "Hi heidi! You've successfully authenticated.", "heidi"),
    (LaunchpadProvider, "successfully authenticated as ivan", "ivan"),
    (NotABugProvider, "Hi there, judy! You've successfully authenticated...", "judy"),
    (SourceHutProvider, "Welcome to sourcehut, karen!", "karen"),
    (CodingProvider, "Hi lee! You've successfully authenticated.", "lee"),
    (CodeupProvider, "Welcome to Codeup, mallory!", "mallory"),
    (GiteeProvider, "Hi nancy! You've successfully authenticated.", "nancy"),
    (GitFlicProvider, "Hi olivia! You've successfully authenticated.", "olivia"),
]

# Providers whose success path can also resolve without a personal-name
# banner (key-confirmation style) — same class list, generic banner.
GENERIC_SUCCESS = [
    (BitbucketProvider, "authenticated via ssh key."),
    (DataOpsProvider, "You've successfully authenticated."),
    (LaunchpadProvider, "You've successfully authenticated."),
]


class TestProviderSuccessBanners:
    """Every provider authenticates on its documented banner shape."""

    @pytest.mark.parametrize("provider_cls,banner,expected_username", PROVIDER_MATRIX)
    async def test_success_banner_authenticates_and_extracts_username(
        self, monkeypatch, provider_cls, banner, expected_username
    ):
        provider = provider_cls()
        _fake_ssh(monkeypatch, provider, 0, banner)
        result = await provider.validate_key("key")
        assert result["reachable"] is True
        assert result["authenticated"] is True
        assert result["error"] is None
        assert result["username"] == expected_username
        assert result["banner"] == banner

    @pytest.mark.parametrize("provider_cls,banner", GENERIC_SUCCESS)
    async def test_generic_success_without_name_banner(
        self, monkeypatch, provider_cls, banner
    ):
        provider = provider_cls()
        _fake_ssh(monkeypatch, provider, 0, banner)
        result = await provider.validate_key("key")
        assert result["authenticated"] is True
        assert result["username"] is None


class TestProviderFailureBanners:
    """Denied and unreachable classifications are shared across providers."""

    @pytest.mark.parametrize("provider_cls", [cls for cls, _, _ in PROVIDER_MATRIX])
    async def test_permission_denied(self, monkeypatch, provider_cls):
        provider = provider_cls()
        _fake_ssh(monkeypatch, provider, 255, DENIED_BANNER)
        result = await provider.validate_key("key")
        assert result["reachable"] is True
        assert result["authenticated"] is False
        assert result["username"] is None
        assert "not authorized" in result["error"]

    @pytest.mark.parametrize("provider_cls", [cls for cls, _, _ in PROVIDER_MATRIX])
    async def test_connection_refused_marks_unreachable(
        self, monkeypatch, provider_cls
    ):
        provider = provider_cls()
        _fake_ssh(monkeypatch, provider, 255, UNREACHABLE_BANNER)
        result = await provider.validate_key("key")
        assert result["reachable"] is False
        assert result["authenticated"] is False
        assert result["error"] is not None

    @pytest.mark.parametrize("provider_cls", [cls for cls, _, _ in PROVIDER_MATRIX])
    async def test_unrecognized_banner_is_not_authenticated(
        self, monkeypatch, provider_cls
    ):
        provider = provider_cls()
        _fake_ssh(monkeypatch, provider, 0, "some totally unrelated text")
        result = await provider.validate_key("key")
        assert result["reachable"] is True
        assert result["authenticated"] is False


class TestSpecialBannerBranches:
    """Provider-specific success/fallback branches beyond the matrix."""

    async def test_huggingface_anonymous_is_not_authenticated(self, monkeypatch):
        provider = HuggingFaceProvider()
        _fake_ssh(monkeypatch, provider, 0, "Hi anonymous, welcome to Hugging Face!")
        result = await provider.validate_key("key")
        assert result["reachable"] is True
        assert result["authenticated"] is False
        assert "Anonymous" in result["error"]

    async def test_huggingface_generic_fallback_banner(self, monkeypatch):
        provider = HuggingFaceProvider()
        _fake_ssh(
            monkeypatch, provider, 0, "Hi pia! You've successfully authenticated."
        )
        result = await provider.validate_key("key")
        assert result["authenticated"] is True
        assert result["username"] == "pia"

    async def test_codeberg_generic_success_fallback(self, monkeypatch):
        # "successfully authenticated" without the "Hi there," greeting.
        provider = CodebergProvider()
        _fake_ssh(
            monkeypatch, provider, 0, "Hi quinn! You've successfully authenticated."
        )
        result = await provider.validate_key("key")
        assert result["authenticated"] is True
        assert result["username"] == "quinn"

    async def test_sourcehut_generic_success_fallback(self, monkeypatch):
        provider = SourceHutProvider()
        _fake_ssh(
            monkeypatch, provider, 0, "Hi rob! You've successfully authenticated."
        )
        result = await provider.validate_key("key")
        assert result["authenticated"] is True
        assert result["username"] == "rob"

    async def test_codeup_generic_success_fallback(self, monkeypatch):
        provider = CodeupProvider()
        _fake_ssh(
            monkeypatch, provider, 0, "Hi sam! You've successfully authenticated."
        )
        result = await provider.validate_key("key")
        assert result["authenticated"] is True
        assert result["username"] == "sam"

    async def test_gitee_fallback_extractor_without_hi_greeting(self, monkeypatch):
        # Regression (Phase 4 fresh-eyes A/B probe): the no-"Hi"-match case
        # must fall back to the shared banner heuristics, exactly like the
        # pre-refactor implementation.
        provider = GiteeProvider()
        _fake_ssh(
            monkeypatch,
            provider,
            0,
            "successfully authenticated as bob",
        )
        result = await provider.validate_key("key")
        assert result["authenticated"] is True
        assert result["username"] == "bob"


# ---------------------------------------------------------------------------
# ls-remote URL shapes (owner/repo -> scp-style string per provider)
# ---------------------------------------------------------------------------
URL_MATRIX = [
    (BitbucketProvider, "git@bitbucket.org:acme/proj.git"),
    (CodebergProvider, "git@codeberg.org:acme/proj.git"),
    (HuggingFaceProvider, "git@hf.co:acme/proj.git"),
    (AssemblaProvider, "git@git.assembla.com:acme/proj.git"),
    (BolticProvider, "git@ssh.git.boltic.io:acme/proj.git"),
    (DataOpsProvider, "git@app.dataops.live:acme/proj.git"),
    (FramagitProvider, "git@framagit.org:acme/proj.git"),
    (GitVerseProvider, "git@gitverse.ru:acme/proj.git"),
    (LaunchpadProvider, "git@git.launchpad.net:acme/proj"),
    (NotABugProvider, "git@notabug.org:acme/proj.git"),
    (SourceHutProvider, "git@git.sr.ht:~acme/proj"),
    (CodingProvider, "git@e.coding.net:acme/proj.git"),
    (CodeupProvider, "git@codeup.aliyun.com:acme/proj.git"),
    (GiteeProvider, "git@gitee.com:acme/proj.git"),
    (GitFlicProvider, "git@gitflic.ru:acme/proj.git"),
]


class TestRepoUrlShapes:
    """Each provider builds its documented ls-remote URL."""

    @pytest.mark.parametrize("provider_cls,expected_url", URL_MATRIX)
    async def test_repo_url(self, monkeypatch, provider_cls, expected_url):
        provider = provider_cls()
        captured = _capture_ls(monkeypatch, provider_cls, provider)
        assert await provider.test_repository_access("key", "acme", "proj") is True
        assert captured["url"] == expected_url


class TestIdentifyAndOrgStubs:
    """identify_user wraps validate_key; org discovery stubs are explicit."""

    @pytest.mark.parametrize("provider_cls,banner,expected_username", PROVIDER_MATRIX)
    async def test_identify_user_returns_validated_username(
        self, monkeypatch, provider_cls, banner, expected_username
    ):
        provider = provider_cls()
        _fake_ssh(monkeypatch, provider, 0, banner)
        assert await provider.identify_user("key") == expected_username

    @pytest.mark.parametrize(
        "provider_cls",
        # HuggingFaceProvider is excluded: unlike the others it implements
        # real heuristic org discovery (network probes) rather than a stub —
        # exercised with fakes when PLAN 4.4 deduplicates that logic.
        [cls for cls, _, _ in PROVIDER_MATRIX if cls is not HuggingFaceProvider],
    )
    async def test_org_discovery_stub_returns_empty(self, provider_cls):
        # Documented current behavior; Phase 5 (PLAN) replaces these stubs
        # with capability-driven implementations.
        provider = provider_cls()
        orgs = await provider.discover_organizations("key", "someone")
        assert orgs == []


class TestAzureDevOpsRepoUrl:
    """ADO SSH URLs need org/project/repo; owner is the compound form."""

    async def test_compound_owner_builds_three_segment_url(self, monkeypatch):
        # v3/{org}/{project}/{repo} — owner must carry "organization/project".
        # ADO works with or without a .git suffix; the provider omits it.
        p = AzureDevOpsProvider()
        captured = _capture_ls(monkeypatch, AzureDevOpsProvider, p)
        assert await p.test_repository_access("key", "acme/web", "api") is True
        assert captured["url"] == "git@ssh.dev.azure.com:v3/acme/web/api"

    async def test_flat_owner_builds_documented_two_segment_url(self, monkeypatch):
        # A bare org (no /project) cannot form a valid v3 URL; behavior is
        # deterministic and documented in the method docstring.
        p = AzureDevOpsProvider()
        captured = _capture_ls(monkeypatch, AzureDevOpsProvider, p)
        await p.test_repository_access("key", "acme", "api")
        assert captured["url"] == "git@ssh.dev.azure.com:v3/acme/api"


class TestAzureDevOpsValidateKey:
    """Banner classification for the Azure DevOps SSH endpoint."""

    async def test_success_banner_extracts_username(self, monkeypatch):
        p = AzureDevOpsProvider()

        async def fake_ssh(private_key_path, command=None):
            return 0, "", "Successfully authenticated as nina via SSH."

        monkeypatch.setattr(p, "_run_ssh_command", fake_ssh)
        result = await p.validate_key("key")
        assert result["reachable"] is True
        assert result["authenticated"] is True
        assert result["username"] == "nina"

    async def test_permission_denied_is_auth_failure(self, monkeypatch):
        p = AzureDevOpsProvider()

        async def fake_ssh(private_key_path, command=None):
            return 255, "", "Permission denied (publickey)."

        monkeypatch.setattr(p, "_run_ssh_command", fake_ssh)
        result = await p.validate_key("key")
        assert result["reachable"] is True
        assert result["authenticated"] is False
        assert "not authorized" in result["error"]

    async def test_connection_refused_marks_unreachable(self, monkeypatch):
        p = AzureDevOpsProvider()

        async def fake_ssh(private_key_path, command=None):
            return (
                255,
                "",
                "ssh: connect to host ssh.dev.azure.com port 22: Connection refused",
            )

        monkeypatch.setattr(p, "_run_ssh_command", fake_ssh)
        result = await p.validate_key("key")
        assert result["reachable"] is False
        assert result["authenticated"] is False

    async def test_unknown_error_surfaces_generic_message(self, monkeypatch):
        p = AzureDevOpsProvider()

        async def fake_ssh(private_key_path, command=None):
            return 42, "", "something unexpected"

        monkeypatch.setattr(p, "_run_ssh_command", fake_ssh)
        result = await p.validate_key("key")
        assert result["authenticated"] is False
        assert result["error"] == "Authentication failed - unknown error"


# ---------------------------------------------------------------------------
# Org-discovery capabilities (PLAN 5.1/5.2)
# ---------------------------------------------------------------------------
EXPECTED_CAPABILITIES = {
    GitHubProvider: "api",
    GitHubEnterpriseProvider: "none",  # no github.com API on GHE instances
    HuggingFaceProvider: "heuristic",
    GiteaProvider: "token-required",
    CodebergProvider: "token-required",
    GiteeProvider: "token-required",
    AzureDevOpsProvider: "none",
    BitbucketProvider: "none",
    NotABugProvider: "none",  # API disabled server-side (verified 2026-12-03)
}


class TestOrgDiscoveryCapabilities:
    """Capability metadata drives the honest JSON reporting (PLAN 5.1)."""

    @staticmethod
    def _instance(cls):
        if cls is GitHubEnterpriseProvider:
            return cls("ghe.corp.example.com")
        return cls()

    def test_expected_capabilities(self):
        from keychecker.plugins.registry import PROVIDER_SPECS

        by_name = {spec.name: spec for spec in PROVIDER_SPECS}
        for cls, capability in EXPECTED_CAPABILITIES.items():
            provider = self._instance(cls)
            assert provider.ORG_DISCOVERY_CAPABILITY == capability, cls.__name__
            # registry mirrors the class attribute (single source of truth);
            # GHE is a custom-TARGET class (display-name config), not a
            # registry row — its SaaS sibling GitHubProvider is the row.
            if provider.config.name in by_name:
                spec = by_name[provider.config.name]
                assert spec.org_discovery == capability, spec.name

    def test_all_capabilities_are_known_values(self):
        from keychecker.plugins.registry import PROVIDER_SPECS

        valid = {"none", "api", "heuristic", "token-required"}
        for spec in PROVIDER_SPECS:
            assert spec.org_discovery in valid, spec.name

    def test_registry_has_no_none_capability_without_reason(self):
        # Documented "none" providers: everything except the five
        # implemented ones (limitations recorded in the README table).
        from keychecker.plugins.registry import PROVIDER_SPECS

        implemented = {"github", "huggingface", "gitea", "codeberg", "gitee"}
        for spec in PROVIDER_SPECS:
            if spec.name not in implemented:
                assert spec.org_discovery == "none", spec.name


class TestTokenGatedOrgClients:
    """Gitea/Forgejo-family + Gitee org API clients (PLAN 5.2)."""

    @staticmethod
    def _capture_fetch(monkeypatch, provider, payload):
        captured: Dict[str, Any] = {}

        async def fake_fetch(url, headers=None):
            captured["url"] = url
            captured["headers"] = headers
            return payload

        monkeypatch.setattr(provider, "_fetch_json", fake_fetch)
        return captured

    @pytest.mark.parametrize("provider_cls", [GiteaProvider, CodebergProvider])
    async def test_gitea_family_parses_org_names(self, monkeypatch, provider_cls):
        provider = provider_cls(api_token="tok123")
        payload = [
            {"id": 1, "username": "acme"},
            {"id": 2, "login": "other"},  # API-variant fallback key
            {"id": 3},  # no name -> skipped
            "not-a-dict",  # skipped
        ]
        captured = self._capture_fetch(monkeypatch, provider, payload)
        orgs = await provider.discover_organizations("key", "alice")
        assert orgs == ["acme", "other"]
        assert "/api/v1/users/alice/orgs" in captured["url"]
        assert captured["headers"]["Authorization"] == "token tok123"

    @pytest.mark.parametrize("provider_cls", [GiteaProvider, CodebergProvider])
    async def test_no_token_returns_empty_without_api_call(
        self, monkeypatch, provider_cls
    ):
        provider = provider_cls()  # no token

        async def fail_fetch(url, headers=None):
            raise AssertionError("API must not be called without a token")

        monkeypatch.setattr(provider, "_fetch_json", fail_fetch)
        assert await provider.discover_organizations("key", "alice") == []

    @pytest.mark.parametrize("provider_cls", [GiteaProvider, CodebergProvider])
    async def test_non_list_payload_is_ignored(self, monkeypatch, provider_cls):
        provider = provider_cls(api_token="tok123")
        self._capture_fetch(monkeypatch, provider, {"message": "error"})
        assert await provider.discover_organizations("key", "alice") == []

    async def test_gitee_parses_logins_and_sends_bearer(self, monkeypatch):
        provider = GiteeProvider(api_token="tok456")
        captured = self._capture_fetch(
            monkeypatch, provider, [{"login": "acme"}, {"id": 2}]
        )
        orgs = await provider.discover_organizations("key", "alice")
        assert orgs == ["acme"]
        assert "/api/v5/users/alice/orgs" in captured["url"]
        assert captured["headers"]["Authorization"] == "Bearer tok456"

    async def test_gitee_no_token_returns_empty(self, monkeypatch):
        provider = GiteeProvider()

        async def fail_fetch(url, headers=None):
            raise AssertionError("API must not be called without a token")

        monkeypatch.setattr(provider, "_fetch_json", fail_fetch)
        assert await provider.discover_organizations("key", "alice") == []
