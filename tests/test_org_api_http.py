"""
HTTP org-discovery tests over a real local aiohttp server (PLAN 5.4).

The fakes in tests/test_org_and_parallel.py replace aiohttp responses
entirely — they prove the decision logic (retry, honest rate-limit
reporting) but not the wire behavior: URL construction, header emission
(User-Agent / Accept / Authorization), real JSON parsing, and status
plumbing were never exercised. These tests point the providers at an
in-process ``aiohttp.test_utils.TestServer`` bound to 127.0.0.1: real
HTTP over real sockets, still zero external network (CONTRIBUTING.md).

Scope discipline: the rate-limit header matrix stays with the fakes
(tests/test_org_and_parallel.py); exactly one test here re-checks the
retry loop end-to-end over a real transport.
"""

import socket
from typing import Any, Dict, List, Optional

import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer

from keychecker.plugins.codeberg import CodebergProvider
from keychecker.plugins.gitea import GiteaProvider
from keychecker.plugins.gitee import GiteeProvider
from keychecker.plugins.github import GitHubProvider

# Behavior holder shape shared by both fixture servers. Tests mutate
# ``server.behavior["mode"]`` between requests (NOT aiohttp Application
# state, which is deprecated to change once the server has started).
Behavior = Dict[str, Any]


def _closed_port() -> int:
    """Grab an ephemeral port and release it — nothing listens there."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


@pytest.fixture
async def github_api_server():
    """GitHub-API-shaped server on localhost; records each request.

    Modes: ``ok`` (200 with ``orgs`` logins), ``notfound`` (404),
    ``error`` (500), ``ratelimited`` (403 + Retry-After: 0), ``badjson``
    (200 with a non-JSON body).
    """
    log: List[Dict[str, Any]] = []
    behavior: Behavior = {"mode": "ok", "orgs": ["acme", "devtools"]}

    async def orgs_handler(request: web.Request) -> web.Response:
        log.append({"path": request.path, "headers": dict(request.headers)})
        mode = behavior["mode"]
        if mode == "ok":
            return web.json_response([{"login": name} for name in behavior["orgs"]])
        if mode == "notfound":
            return web.json_response({"message": "Not Found"}, status=404)
        if mode == "error":
            return web.json_response({"message": "boom"}, status=500)
        if mode == "ratelimited":
            return web.json_response(
                {"message": "rate limited"},
                status=403,
                headers={"Retry-After": "0"},
            )
        # "badjson": a 200 whose body is not JSON (e.g. a captive portal
        # or an HTML error page) — json() must fail and be swallowed.
        return web.Response(
            text="<html>not json</html>", status=200, content_type="text/html"
        )

    app = web.Application()
    app.router.add_get("/users/{user}/orgs", orgs_handler)
    server = TestServer(app)
    server.requests_log = log  # type: ignore[attr-defined]
    server.behavior = behavior  # type: ignore[attr-defined]
    server.providers = []  # type: ignore[attr-defined]
    await server.start_server()
    try:
        yield server
    finally:
        # Providers register themselves via _github_provider; close any
        # aiohttp sessions they opened so tests leave no ResourceWarnings.
        for provider in server.providers:  # type: ignore[attr-defined]
            await provider.cleanup()
        await server.close()


@pytest.fixture
async def gitea_api_server():
    """Gitea/Forgejo ``/api/v1/users/{user}/orgs``-shaped local server.

    Modes: ``ok`` (200 with ``payload``), ``notalist`` (200 with a
    non-list JSON body).
    """
    log: List[Dict[str, Any]] = []
    behavior: Behavior = {
        "mode": "ok",
        "payload": [
            {"username": "acme"},
            {"login": "loginorg"},
            {"unrelated": 1},
            "junk-string",
        ],
    }

    async def orgs_handler(request: web.Request) -> web.Response:
        log.append({"path": request.path, "headers": dict(request.headers)})
        if behavior["mode"] == "ok":
            return web.json_response(behavior["payload"])
        return web.json_response({"message": "not a list"}, status=200)

    app = web.Application()
    app.router.add_get("/api/v1/users/{user}/orgs", orgs_handler)
    server = TestServer(app)
    server.requests_log = log  # type: ignore[attr-defined]
    server.behavior = behavior  # type: ignore[attr-defined]
    await server.start_server()
    try:
        yield server
    finally:
        await server.close()


def _github_provider(server: TestServer, token: Optional[str] = None) -> GitHubProvider:
    provider = GitHubProvider(
        timeout=5, concurrency=2, api_token=token, show_progress=False
    )
    provider.api_base_url = str(server.make_url("/")).rstrip("/")
    server.providers.append(provider)  # type: ignore[attr-defined]
    return provider


async def _no_heuristic(provider: GitHubProvider, monkeypatch) -> None:
    """Fail loudly if the SSH-probing heuristic fallback is triggered."""

    async def forbidden(*args, **kwargs):
        raise AssertionError("heuristic must not run when the API works")

    monkeypatch.setattr(provider, "_discover_organizations_heuristic", forbidden)


class TestGitHubApiOverHttp:
    async def test_success_returns_logins_and_wire_headers(self, github_api_server):
        provider = _github_provider(github_api_server)
        orgs = await provider._get_user_organizations_via_api("octocat")

        assert orgs == ["acme", "devtools"]
        assert provider.rate_limited is False
        request = github_api_server.requests_log[0]
        assert request["path"] == "/users/octocat/orgs"
        assert request["headers"]["User-Agent"] == "KeyChecker/1.0.0"
        assert request["headers"]["Accept"] == "application/vnd.github.v3+json"
        assert "Authorization" not in request["headers"]

    async def test_token_sent_with_github_scheme(self, github_api_server):
        provider = _github_provider(github_api_server, token="t-123")
        await provider._get_user_organizations_via_api("octocat")
        assert (
            github_api_server.requests_log[0]["headers"]["Authorization"]
            == "token t-123"
        )

    async def test_404_means_no_orgs_without_retry(self, github_api_server):
        github_api_server.behavior["mode"] = "notfound"
        provider = _github_provider(github_api_server)
        assert await provider._get_user_organizations_via_api("ghost") == []
        # 404 is a definitive answer — the bounded retry must not fire.
        assert len(github_api_server.requests_log) == 1

    async def test_500_is_an_error_but_not_rate_limited(self, github_api_server):
        github_api_server.behavior["mode"] = "error"
        provider = _github_provider(github_api_server)
        assert await provider._get_user_organizations_via_api("octocat") == []
        assert provider.rate_limited is False
        assert len(github_api_server.requests_log) == 1

    async def test_rate_limit_retries_once_over_real_transport(self, github_api_server):
        # The header matrix lives with the fakes; here the whole
        # retry-then-give-up loop runs against real aiohttp responses.
        github_api_server.behavior["mode"] = "ratelimited"
        provider = _github_provider(github_api_server)
        assert await provider._get_user_organizations_via_api("octocat") == []
        assert provider.rate_limited is True
        assert len(github_api_server.requests_log) == 2

    async def test_non_json_200_body_is_nothing_discoverable(self, github_api_server):
        github_api_server.behavior["mode"] = "badjson"
        provider = _github_provider(github_api_server)
        assert await provider._get_user_organizations_via_api("octocat") == []
        assert provider.rate_limited is False

    async def test_discover_organizations_uses_api_without_heuristic(
        self, github_api_server, monkeypatch
    ):
        provider = _github_provider(github_api_server)
        await _no_heuristic(provider, monkeypatch)
        orgs = await provider.discover_organizations("unused-key", "octocat")
        assert orgs == ["acme", "devtools"]

    async def test_discover_organizations_falls_back_to_heuristic(
        self, github_api_server, monkeypatch
    ):
        github_api_server.behavior["mode"] = "notfound"
        provider = _github_provider(github_api_server)

        async def heuristic(private_key_path, username):
            return ["heu-org"]

        monkeypatch.setattr(provider, "_discover_organizations_heuristic", heuristic)
        orgs = await provider.discover_organizations("unused-key", "octocat")
        assert orgs == ["heu-org"]

    async def test_discover_organizations_only_full_json(
        self, github_api_server, monkeypatch
    ):
        provider = _github_provider(github_api_server)

        async def identify(private_key_path):
            return "octocat"

        monkeypatch.setattr(provider, "identify_user", identify)
        result = await provider.discover_organizations_only("unused-key")

        assert result["server"] == "github"
        assert result["username"] == "octocat"
        assert result["organizations"] == ["acme", "devtools"]
        assert result["discovery_method"] == "api"
        assert result["rate_limited"] is False
        assert result["org_discovery_note"] is None
        assert result["api_token_provided"] is False
        assert result["error"] is None

    async def test_cleanup_closes_session(self, github_api_server):
        provider = _github_provider(github_api_server)
        await provider._get_user_organizations_via_api("octocat")
        assert provider._session is not None
        await provider.cleanup()
        assert provider._session is None
        # Second call must be a safe no-op.
        await provider.cleanup()


class TestFetchJsonTransport:
    """BaseGitProvider._fetch_json against real HTTP (shared by the
    Gitea family and any future API consumer)."""

    async def test_other_error_status_raises_runtime_error(self, github_api_server):
        github_api_server.behavior["mode"] = "error"
        provider = _github_provider(github_api_server)
        url = str(github_api_server.make_url("/users/x/orgs"))
        with pytest.raises(RuntimeError, match="HTTP 500"):
            await provider._fetch_json(url)

    async def test_404_returns_none(self, github_api_server):
        github_api_server.behavior["mode"] = "notfound"
        provider = _github_provider(github_api_server)
        url = str(github_api_server.make_url("/users/x/orgs"))
        assert await provider._fetch_json(url) is None

    async def test_connection_refused_returns_none(self):
        provider = GitHubProvider(show_progress=False)
        url = f"http://127.0.0.1:{_closed_port()}/users/x/orgs"
        assert await provider._fetch_json(url) is None


class TestGiteaFamilyApiOverHttp:
    async def test_fetch_gitea_family_orgs_success(self, gitea_api_server):
        provider = GitHubProvider(show_progress=False)  # helper lives on base
        base = str(gitea_api_server.make_url("/")).rstrip("/")
        orgs = await provider._fetch_gitea_family_orgs(base, "octocat", "gitea-tok")

        assert orgs == ["acme", "loginorg"]
        request = gitea_api_server.requests_log[0]
        assert request["path"] == "/api/v1/users/octocat/orgs"
        assert request["headers"]["Authorization"] == "token gitea-tok"

    async def test_non_list_payload_yields_no_orgs(self, gitea_api_server):
        gitea_api_server.behavior["mode"] = "notalist"
        provider = GitHubProvider(show_progress=False)
        base = str(gitea_api_server.make_url("/")).rstrip("/")
        assert await provider._fetch_gitea_family_orgs(base, "octocat", "t") == []


class TestTokenGatesNeverHitNetwork:
    async def _forbidden_fetch(self, *args, **kwargs):
        raise AssertionError("no-token provider must not call the org API")

    async def test_gitea_without_token_returns_empty(self, monkeypatch):
        provider = GiteaProvider(show_progress=False)
        assert provider.api_token is None
        monkeypatch.setattr(provider, "_fetch_gitea_family_orgs", self._forbidden_fetch)
        assert await provider.discover_organizations("k", "octocat") == []

    async def test_codeberg_without_token_returns_empty(self, monkeypatch):
        provider = CodebergProvider(show_progress=False)
        assert provider.api_token is None
        monkeypatch.setattr(provider, "_fetch_gitea_family_orgs", self._forbidden_fetch)
        assert await provider.discover_organizations("k", "octocat") == []

    async def test_gitee_without_token_returns_empty(self, monkeypatch):
        provider = GiteeProvider(show_progress=False)
        assert provider.api_token is None
        monkeypatch.setattr(provider, "_fetch_json", self._forbidden_fetch)
        assert await provider.discover_organizations("k", "octocat") == []

    async def test_gitee_endpoint_shape_and_bearer_scheme(self, monkeypatch):
        # Lookup-table rule: pin Gitee's v5 endpoint and Bearer auth,
        # plus the login/username field extraction.
        provider = GiteeProvider(show_progress=False)
        provider.api_token = "gitee-tok"
        captured: Dict[str, Any] = {}

        async def fake_fetch(url, headers=None):
            captured["url"] = url
            captured["headers"] = headers
            return [{"login": "org-a"}, {"username": "org-b"}, "junk"]

        monkeypatch.setattr(provider, "_fetch_json", fake_fetch)
        orgs = await provider.discover_organizations("k", "octocat")
        assert captured["url"] == "https://gitee.com/api/v5/users/octocat/orgs"
        assert captured["headers"] == {"Authorization": "Bearer gitee-tok"}
        assert orgs == ["org-a", "org-b"]
