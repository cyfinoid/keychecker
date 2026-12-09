"""
Tests for the custom-org discovery options (--org / --no-org-discovery) and
for concurrent multi-provider validation (validate_servers_streaming).
"""

import asyncio

import pytest

from keychecker.cli import _normalize_orgs, create_parser, validate_args
from keychecker.core.server_validator import ServerValidator
from keychecker.plugins.base import BaseGitProvider, ServerConfig
from keychecker.plugins.github import GitHubProvider
from keychecker.utils.output import OutputFormatter


# --------------------------------------------------------------------------- #
# Fakes
# --------------------------------------------------------------------------- #
class FakeProvider(BaseGitProvider):
    """Concrete provider with fully controllable discovery behaviour."""

    # Simulates a provider with working auto-discovery (base skips the
    # discover_organizations call for capability "none" — PLAN 5.1).
    ORG_DISCOVERY_CAPABILITY = "heuristic"

    def __init__(self, username="alice", discovered=None, accessible=None, **kwargs):
        super().__init__(
            ServerConfig(name="fake", hostname="fake.example.com"),
            show_progress=False,
            **kwargs,
        )
        self._username = username
        self._discovered = discovered if discovered is not None else []
        # Set of "owner/repo" strings that should report as accessible.
        self._accessible = set(accessible or [])
        self.discover_called = False

    async def validate_key(self, private_key_path):
        return {"reachable": True, "username": self._username, "authenticated": True}

    async def identify_user(self, private_key_path):
        return self._username

    async def discover_organizations(self, private_key_path, username):
        self.discover_called = True
        return list(self._discovered)

    async def test_repository_access(self, private_key_path, owner, repo_name):
        return f"{owner}/{repo_name}" in self._accessible


# --------------------------------------------------------------------------- #
# CLI: --org / --no-org-discovery parsing and normalisation
# --------------------------------------------------------------------------- #
class TestOrgArgParsing:
    def test_org_repeatable(self):
        parser = create_parser()
        args = parser.parse_args(["key", "--org", "acme", "--org", "foo"])
        assert args.org == ["acme", "foo"]

    def test_no_org_discovery_flag(self):
        parser = create_parser()
        args = parser.parse_args(["key", "--org", "acme", "--no-org-discovery"])
        assert args.no_org_discovery is True

    def test_normalize_splits_commas_and_dedupes(self):
        # Repeatable + comma-separated + duplicates + whitespace all handled.
        assert _normalize_orgs(["acme", "foo,bar", " acme ", "baz,"]) == [
            "acme",
            "foo",
            "bar",
            "baz",
        ]

    def test_normalize_none_is_empty(self):
        assert _normalize_orgs(None) == []


class TestOrgArgGuards:
    def _base_argv(self, tmp_path, extra):
        key = tmp_path / "key"
        key.write_text("dummy")
        return [str(key)] + extra

    def test_org_requires_discovery(self, tmp_path):
        parser = create_parser()
        args = parser.parse_args(self._base_argv(tmp_path, ["--org", "acme"]))
        with pytest.raises(SystemExit) as exc:
            validate_args(args)
        assert exc.value.code == 1

    def test_no_org_discovery_requires_org(self, tmp_path):
        disco = tmp_path / "repos.txt"
        disco.write_text("r\n")
        parser = create_parser()
        args = parser.parse_args(
            self._base_argv(
                tmp_path,
                [
                    "--discovery",
                    str(disco),
                    "--validate",
                    "github",
                    "--no-org-discovery",
                ],
            )
        )
        with pytest.raises(SystemExit) as exc:
            validate_args(args)
        assert exc.value.code == 1

    def test_org_with_discovery_ok(self, tmp_path):
        disco = tmp_path / "repos.txt"
        disco.write_text("r\n")
        parser = create_parser()
        args = parser.parse_args(
            self._base_argv(
                tmp_path,
                ["--discovery", str(disco), "--validate", "github", "--org", "acme"],
            )
        )
        validate_args(args)  # should not raise
        assert args.org == ["acme"]


# --------------------------------------------------------------------------- #
# Base provider: org merging helpers
# --------------------------------------------------------------------------- #
class TestOrgMergeHelpers:
    def test_merge_dedupes_manual_first(self):
        assert BaseGitProvider._merge_orgs(["acme", "foo"], ["foo", "bar"]) == [
            "acme",
            "foo",
            "bar",
        ]

    def test_merge_drops_falsey(self):
        from typing import Any, cast

        # None in a str list is type-wrong on purpose — the helper must
        # still drop it (defensive behavior)
        falsy = cast(Any, ["", None])
        assert BaseGitProvider._merge_orgs(["", "acme"], falsy) == ["acme"]

    @pytest.mark.parametrize(
        "base,manual,via_api,expected",
        [
            ("heuristic", [], True, "heuristic"),
            ("api", [], True, "api"),
            (None, [], False, None),
            ("heuristic", ["acme"], True, "manual+heuristic"),
            ("api", ["acme"], False, "manual"),
            (None, ["acme"], False, "manual"),
        ],
    )
    def test_method_label(self, base, manual, via_api, expected):
        assert BaseGitProvider._org_discovery_method(base, manual, via_api) == expected


# --------------------------------------------------------------------------- #
# Base provider: discovery honours manual orgs and the skip switch
# --------------------------------------------------------------------------- #
class TestDiscoveryWithManualOrgs:
    def test_orgs_only_merges_manual_and_discovered(self):
        provider = FakeProvider(username="alice", discovered=["autoorg"])
        result = asyncio.run(
            provider.discover_organizations_only("k", manual_orgs=["acme"])
        )
        assert result["organizations"] == ["acme", "autoorg"]
        assert result["manual_organizations"] == ["acme"]
        assert result["discovery_method"] == "manual+heuristic"
        assert provider.discover_called is True

    def test_orgs_only_skip_api(self):
        provider = FakeProvider(username="alice", discovered=["autoorg"])
        result = asyncio.run(
            provider.discover_organizations_only(
                "k", manual_orgs=["acme"], discover_via_api=False
            )
        )
        assert result["organizations"] == ["acme"]
        assert result["discovery_method"] == "manual"
        assert provider.discover_called is False

    def test_orgs_only_manual_without_username(self):
        # No username but a manual org is still a usable target.
        provider = FakeProvider(username=None)
        result = asyncio.run(
            provider.discover_organizations_only(
                "k", manual_orgs=["acme"], discover_via_api=False
            )
        )
        assert result["error"] is None
        assert result["organizations"] == ["acme"]

    def test_repos_manual_org_becomes_target(self):
        provider = FakeProvider(
            username="alice", discovered=[], accessible={"acme/secret"}
        )
        result = asyncio.run(
            provider.discover_repositories(
                "k", ["secret"], manual_orgs=["acme"], discover_via_api=False
            )
        )
        full_names = [r["full_name"] for r in result["accessible_repositories"]]
        assert "acme/secret" in full_names
        assert result["organizations"] == ["acme"]
        assert provider.discover_called is False

    def test_repos_api_discovery_merges_with_manual(self):
        # discover_via_api=True path: discovered orgs merge behind manual ones.
        provider = FakeProvider(
            username="alice",
            discovered=["autoorg"],
            accessible={"alice/secret", "autoorg/secret", "acme/secret"},
        )
        result = asyncio.run(
            provider.discover_repositories(
                "k", ["secret"], manual_orgs=["acme"], discover_via_api=True
            )
        )
        assert provider.discover_called is True
        assert result["organizations"] == ["acme", "autoorg"]
        owners = {r["owner"] for r in result["accessible_repositories"]}
        assert owners == {"alice", "acme", "autoorg"}

    def test_repos_no_username_uses_manual_only(self):
        provider = FakeProvider(username=None, accessible={"acme/secret"})
        result = asyncio.run(
            provider.discover_repositories(
                "k", ["secret"], manual_orgs=["acme"], discover_via_api=False
            )
        )
        assert result["username"] is None
        assert not result["errors"]
        assert result["accessible_repositories"][0]["full_name"] == "acme/secret"


# --------------------------------------------------------------------------- #
# GitHub provider override honours manual orgs and the skip switch
# --------------------------------------------------------------------------- #
def _github(username="alice", api_orgs=None, accessible=None):
    """A GitHubProvider with all network/SSH I/O stubbed out."""
    provider = GitHubProvider(show_progress=False)
    api_orgs = api_orgs or []
    accessible = set(accessible or [])

    async def fake_identify(_path):
        return username

    async def fake_api(_username):
        return list(api_orgs)

    async def fake_access(_path, owner, repo):
        return f"{owner}/{repo}" in accessible

    # instance-attribute fakes via setattr (mypy: not method overrides)
    setattr(provider, "identify_user", fake_identify)
    setattr(provider, "_get_user_organizations_via_api", fake_api)
    setattr(provider, "test_repository_access", fake_access)
    return provider


class TestGitHubManualOrgs:
    def test_orgs_only_merges_api_and_manual(self):
        provider = _github(api_orgs=["autoorg"])
        result = asyncio.run(
            provider.discover_organizations_only("k", manual_orgs=["acme"])
        )
        assert result["organizations"] == ["acme", "autoorg"]
        assert result["discovery_method"] == "manual+api"

    def test_orgs_only_skip_api(self):
        provider = _github(api_orgs=["autoorg"])
        result = asyncio.run(
            provider.discover_organizations_only(
                "k", manual_orgs=["acme"], discover_via_api=False
            )
        )
        assert result["organizations"] == ["acme"]
        assert result["discovery_method"] == "manual"

    def test_repositories_skip_api_uses_manual_owner(self):
        provider = _github(api_orgs=["autoorg"], accessible={"acme/secret"})
        result = asyncio.run(
            provider.discover_repositories(
                "k", ["secret"], manual_orgs=["acme"], discover_via_api=False
            )
        )
        assert result["provider"] == "github"
        assert result["organizations"] == ["acme"]
        assert result["discovery_method"] == "manual"
        assert result["accessible_repositories"][0]["full_name"] == "acme/secret"

    def test_orgs_only_no_username_no_manual_errors(self):
        provider = _github(username=None)
        result = asyncio.run(provider.discover_organizations_only("k"))
        assert result["organizations"] == []
        assert result["error"]

    def test_orgs_only_heuristic_fallback(self):
        # API returns nothing -> heuristic runs and its result is used.
        provider = _github(api_orgs=[])

        async def fake_heuristic(_path, _username):
            return ["guessedorg"]

        provider._discover_organizations_heuristic = fake_heuristic
        result = asyncio.run(provider.discover_organizations_only("k"))
        assert result["organizations"] == ["guessedorg"]
        assert result["discovery_method"] == "heuristic"


# --------------------------------------------------------------------------- #
# ServerValidator threads manual-org options through to providers
# --------------------------------------------------------------------------- #
class TestValidatorPassThrough:
    def _validator(self, provider):
        validator = ServerValidator()
        validator.providers = {"fake": provider}
        return validator

    def test_orgs_only_pass_through(self):
        provider = FakeProvider(username="alice", discovered=["autoorg"])
        validator = self._validator(provider)
        result = asyncio.run(
            validator.discover_organizations_only(
                "k", "fake", manual_orgs=["acme"], discover_via_api=False
            )
        )
        assert result["organizations"] == ["acme"]
        assert provider.discover_called is False

    def test_repositories_pass_through(self, tmp_path):
        provider = FakeProvider(username="alice", accessible={"acme/secret"})
        validator = self._validator(provider)
        wordlist = tmp_path / "repos.txt"
        wordlist.write_text("secret\n")
        result = asyncio.run(
            validator.discover_repositories(
                "k", "fake", str(wordlist), manual_orgs=["acme"], discover_via_api=False
            )
        )
        assert result["organizations"] == ["acme"]
        assert result["accessible_repositories"][0]["full_name"] == "acme/secret"

    def test_unsupported_server_raises(self):
        validator = self._validator(FakeProvider())
        with pytest.raises(ValueError):
            asyncio.run(
                validator.discover_organizations_only("k", "nope", manual_orgs=["x"])
            )


# --------------------------------------------------------------------------- #
# Output formatting for manual / combined discovery methods
# --------------------------------------------------------------------------- #
class TestOrgDiscoveryOutput:
    def _fmt(self, info):
        return OutputFormatter(no_banner=True).format_organization_discovery(info)

    def test_manual_only_method(self):
        out = self._fmt(
            {
                "username": "alice",
                "organizations": ["acme"],
                "manual_organizations": ["acme"],
                "discovery_method": "manual",
                "error": None,
            }
        )
        assert "User-supplied organizations: acme" in out
        assert "API discovery off" in out

    def test_combined_method(self):
        out = self._fmt(
            {
                "username": "alice",
                "organizations": ["acme", "autoorg"],
                "manual_organizations": ["acme"],
                "discovery_method": "manual+api",
                "error": None,
            }
        )
        assert "user-supplied orgs + api" in out


# --------------------------------------------------------------------------- #
# Concurrent provider validation
# --------------------------------------------------------------------------- #
class SlowProvider(FakeProvider):
    """Records how many validations run at once."""

    def __init__(self, counter, name):
        super().__init__(username=name)
        self._counter = counter
        self._name = name

    async def validate_key(self, private_key_path):
        self._counter["active"] += 1
        self._counter["peak"] = max(self._counter["peak"], self._counter["active"])
        try:
            await asyncio.sleep(0.05)
        finally:
            self._counter["active"] -= 1
        return {"reachable": True, "username": self._name, "authenticated": True}


class TestParallelValidation:
    def test_streaming_runs_concurrently_and_returns_all(self):
        counter = {"active": 0, "peak": 0}
        validator = ServerValidator(concurrency=10)
        names = ["github", "gitlab", "bitbucket", "gitea"]
        validator.providers = {n: SlowProvider(counter, n) for n in names}

        async def collect():
            out = {}
            async for name, result in validator.validate_servers_streaming("k", names):
                out[name] = result
            return out

        results = asyncio.run(collect())
        assert set(results) == set(names)
        assert all(r["reachable"] for r in results.values())
        # If validation were sequential the peak concurrency would be 1.
        assert counter["peak"] > 1

    def test_streaming_respects_concurrency_bound(self):
        counter = {"active": 0, "peak": 0}
        validator = ServerValidator(concurrency=2)
        names = ["github", "gitlab", "bitbucket", "gitea"]
        validator.providers = {n: SlowProvider(counter, n) for n in names}

        async def drain():
            async for _ in validator.validate_servers_streaming("k", names):
                pass

        asyncio.run(drain())
        assert counter["peak"] <= 2

    def test_streaming_survives_provider_exception(self):
        class Boom(FakeProvider):
            async def validate_key(self, private_key_path):
                raise RuntimeError("kaboom")

        validator = ServerValidator(concurrency=5)
        validator.providers = {
            "github": FakeProvider(username="alice"),
            "gitlab": Boom(),
        }

        async def collect():
            out = {}
            async for name, result in validator.validate_servers_streaming(
                "k", ["github", "gitlab"]
            ):
                out[name] = result
            return out

        results = asyncio.run(collect())
        assert results["github"]["reachable"] is True
        assert results["gitlab"]["reachable"] is False
        assert "kaboom" in results["gitlab"]["error"]


class TestOrgCapabilityReporting:
    """PLAN 5.1/5.3: honest JSON reporting replaces silent empty lists."""

    def _provider(self, capability, **kwargs):
        provider = FakeProvider(**kwargs)
        # ClassVar shadowed per-instance (fake capability) via setattr
        setattr(provider, "ORG_DISCOVERY_CAPABILITY", capability)
        return provider

    def test_none_capability_skips_discovery_and_reports(self):
        provider = self._provider("none", username="alice", discovered=["x"])

        async def fail_discover(_path, _username):
            raise AssertionError("discover_organizations must not be called")

        provider.discover_organizations = fail_discover
        result = asyncio.run(provider.discover_organizations_only("k"))
        assert result["organizations"] == []
        assert result["org_discovery_capability"] == "none"
        assert "not supported" in result["org_discovery_note"]
        assert result["error"] is None

    def test_token_required_without_token_reports_note(self):
        provider = self._provider("token-required", username="alice")
        result = asyncio.run(provider.discover_organizations_only("k"))
        assert result["organizations"] == []
        assert "requires an API token" in result["org_discovery_note"]

    def test_manual_orgs_still_merged_for_none_capability(self):
        provider = self._provider("none", username="alice")
        result = asyncio.run(
            provider.discover_organizations_only("k", manual_orgs=["acme"])
        )
        assert result["organizations"] == ["acme"]
        assert result["discovery_method"] == "manual"
        assert result["org_discovery_note"] is not None

    def test_capability_key_present_on_error_path(self):
        provider = self._provider("none", username=None)
        result = asyncio.run(provider.discover_organizations_only("k"))
        assert result["org_discovery_capability"] == "none"
        assert result["error"]  # could not identify username

    def test_heuristic_capability_runs_discovery(self):
        provider = self._provider("heuristic", username="alice", discovered=["autoorg"])
        result = asyncio.run(provider.discover_organizations_only("k"))
        assert result["organizations"] == ["autoorg"]
        assert result["org_discovery_note"] is None


class _FakeResponse:
    """Minimal aiohttp response stand-in for the org API."""

    def __init__(self, status, headers=None, payload=None):
        self.status = status
        self.headers = headers or {}
        self._payload = payload if payload is not None else []

    async def json(self):
        return self._payload

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False


class _FakeSession:
    """Replays canned responses in order (last one repeats)."""

    def __init__(self, responses):
        self._responses = list(responses)
        self.calls = 0

    def get(self, url, headers=None):
        resp = self._responses[min(self.calls, len(self._responses) - 1)]
        self.calls += 1
        return resp


class TestGitHubRateLimits:
    """PLAN 6.1: bounded wait-and-retry, honest rate_limited reporting."""

    def _provider(self, responses):
        # Direct instance: the _github() helper stubs the very method under
        # test; here we exercise the real API path against a fake session.
        provider = GitHubProvider(show_progress=False)
        sleeps: list = []
        setattr(provider, "_session", _FakeSession(responses))
        setattr(provider, "_sleeps", sleeps)
        return provider, sleeps

    async def _call(self, provider, monkeypatch, sleeps):
        async def fake_sleep(seconds):
            sleeps.append(seconds)  # no inner await: patched name would recurse

        monkeypatch.setattr(asyncio, "sleep", fake_sleep)
        return await provider._get_user_organizations_via_api("alice")

    async def test_success_parses_orgs(self, monkeypatch):
        provider, sleeps = self._provider(
            [_FakeResponse(200, payload=[{"login": "acme"}])]
        )
        orgs = await self._call(provider, monkeypatch, sleeps)
        assert orgs == ["acme"]
        assert provider.rate_limited is False
        assert sleeps == []

    async def test_404_is_not_rate_limit(self, monkeypatch):
        provider, sleeps = self._provider([_FakeResponse(404)])
        orgs = await self._call(provider, monkeypatch, sleeps)
        assert orgs == []
        assert provider.rate_limited is False

    async def test_rate_limit_with_retry_after_then_success(self, monkeypatch):
        provider, sleeps = self._provider(
            [
                _FakeResponse(429, headers={"Retry-After": "7"}),
                _FakeResponse(200, payload=[{"login": "acme"}]),
            ]
        )
        orgs = await self._call(provider, monkeypatch, sleeps)
        assert orgs == ["acme"]
        assert provider.rate_limited is False
        assert sleeps == [7.0]

    async def test_rate_limit_without_headers_gives_up(self, monkeypatch):
        provider, sleeps = self._provider([_FakeResponse(429)])
        orgs = await self._call(provider, monkeypatch, sleeps)
        assert orgs == []
        assert provider.rate_limited is True
        assert sleeps == []

    async def test_second_rate_limit_gives_up(self, monkeypatch):
        provider, sleeps = self._provider(
            [_FakeResponse(429, headers={"Retry-After": "1"})]
        )
        orgs = await self._call(provider, monkeypatch, sleeps)
        assert orgs == []
        assert provider.rate_limited is True
        assert len(sleeps) == 1  # exactly one bounded retry

    async def test_retry_after_capped_at_60s(self, monkeypatch):
        provider, sleeps = self._provider(
            [
                _FakeResponse(403, headers={"Retry-After": "9999"}),
                _FakeResponse(200),
            ]
        )
        await self._call(provider, monkeypatch, sleeps)
        assert sleeps == [60.0]

    async def test_reset_header_capped_at_60s(self, monkeypatch):
        import time as time_mod

        far_future = time_mod.time() + 9999
        provider, sleeps = self._provider(
            [
                _FakeResponse(429, headers={"X-RateLimit-Reset": str(far_future)}),
                _FakeResponse(200),
            ]
        )
        await self._call(provider, monkeypatch, sleeps)
        assert sleeps == [60.0]

    async def test_negative_and_garbage_headers_skipped(self, monkeypatch):
        provider, sleeps = self._provider(
            [
                _FakeResponse(429, headers={"Retry-After": "-5"}),
                _FakeResponse(429, headers={"Retry-After": "not-a-number"}),
            ]
        )
        orgs = await self._call(provider, monkeypatch, sleeps)
        # garbage second header still allows the bounded retry (attempt
        # consumed on branch entry); no wait scheduled for either
        assert orgs == []
        assert provider.rate_limited is True
        assert sleeps == []

    async def test_ratelimit_reset_header_used(self, monkeypatch):
        import time as time_mod

        future = time_mod.time() + 30
        provider, sleeps = self._provider(
            [
                _FakeResponse(403, headers={"X-RateLimit-Reset": str(future)}),
                _FakeResponse(200),
            ]
        )
        await self._call(provider, monkeypatch, sleeps)
        assert 0 < sleeps[0] <= 30

    async def test_other_error_is_not_rate_limit(self, monkeypatch):
        provider, sleeps = self._provider([_FakeResponse(500)])
        orgs = await self._call(provider, monkeypatch, sleeps)
        assert orgs == []
        assert provider.rate_limited is False

    def test_rate_limit_surfaces_in_org_discovery_json(self, monkeypatch):
        provider = _github(api_orgs=None)

        async def limited_api(_username):
            # Mirror what the real method does when still rate-limited after
            # its one bounded retry.
            provider.rate_limited = True
            return []

        provider._get_user_organizations_via_api = limited_api
        result = asyncio.run(provider.discover_organizations_only("k"))
        assert result["rate_limited"] is True
        assert "rate limited" in result["org_discovery_note"]
        assert "--github-token" in result["org_discovery_note"]


class TestPublicRepoFiltering:
    """PLAN 6.2: anonymously-readable repos skipped unless --include-public."""

    @staticmethod
    def _provider(accessible, https_base="https://fake.example.com", public_names=()):
        provider = FakeProvider(username="alice", accessible=accessible, discovered=[])
        provider.config.https_base = https_base
        public = set(public_names)

        async def fake_public(owner, repo):
            return f"{owner}/{repo}" in public

        setattr(provider, "_is_public_repo", fake_public)
        return provider

    def test_public_repo_skipped_by_default(self):
        provider = self._provider({"acme/secret"}, public_names={"acme/secret"})
        result = asyncio.run(
            provider.discover_repositories("k", ["secret"], manual_orgs=["acme"])
        )
        assert result["accessible_repositories"] == []
        assert result["public_repositories_skipped"] == ["acme/secret"]
        # attempts counted exactly once per probe (fresh-eyes fix: skipped
        # repos were double-bumped): username target fails, org target skipped
        assert result["total_attempts"] == 2
        assert result["failed_attempts"] == 1
        assert result["successful_attempts"] == 0

    def test_private_repo_kept(self):
        provider = self._provider({"acme/secret"})  # probe: not public
        result = asyncio.run(
            provider.discover_repositories("k", ["secret"], manual_orgs=["acme"])
        )
        assert [r["full_name"] for r in result["accessible_repositories"]] == [
            "acme/secret"
        ]
        assert result["public_repositories_skipped"] == []

    def test_include_public_keeps_everything(self):
        provider = self._provider({"acme/secret"}, public_names={"acme/secret"})
        result = asyncio.run(
            provider.discover_repositories(
                "k", ["secret"], manual_orgs=["acme"], include_public=True
            )
        )
        assert [r["full_name"] for r in result["accessible_repositories"]] == [
            "acme/secret"
        ]
        assert result["public_repositories_skipped"] == []

    def test_no_https_base_never_filters(self):
        provider = self._provider(
            {"acme/secret"}, https_base=None, public_names={"acme/secret"}
        )

        async def fail_probe(owner, repo):
            raise AssertionError("probe must not run without https_base")

        provider._is_public_repo = fail_probe
        result = asyncio.run(
            provider.discover_repositories("k", ["secret"], manual_orgs=["acme"])
        )
        assert len(result["accessible_repositories"]) == 1
        assert result["public_repositories_skipped"] == []
