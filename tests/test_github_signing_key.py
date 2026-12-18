"""
Tests for the GitHub commit-signing key check.

GitHub keeps SSH authentication keys and SSH signing keys in separate
lists. ``GET /users/{username}/ssh_signing_keys`` is public and returns
``{id, key, title, created_at}`` items; the provider compares the key
blob locally (the key material never leaves the machine). These tests
exercise the provider over real HTTP against an in-process aiohttp
server, plus the output formatter and the CLI integration.
"""

import json
import socket
from typing import Any, Dict, List, Optional

import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer

from keychecker import cli
from keychecker.cli import create_parser, validate_args
from keychecker.plugins.base import BaseGitProvider, ServerConfig
from keychecker.plugins.github import GitHubEnterpriseProvider, GitHubProvider
from keychecker.utils.output import OutputFormatter

SIGNING_KEY = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAITestSigningKeyBlob"
OTHER_KEY = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIOtherKeyBlob"


def _closed_port() -> int:
    """Grab an ephemeral port and release it — nothing listens there."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


@pytest.fixture
async def github_signing_server():
    """Local GitHub-API-shaped server for the signing-key endpoints.

    Modes: ``ok`` (200 with the configured payload), ``notfound`` (404),
    ``ratelimited`` (403), ``unauthorized`` (401), ``error`` (500),
    ``badjson`` (200 with non-JSON body).
    """
    log: List[Dict[str, Any]] = []
    behavior: Dict[str, Any] = {
        "mode": "ok",
        "signing_keys": [
            {
                "id": 42,
                "key": SIGNING_KEY,
                "title": "laptop",
                "created_at": "2026-01-02T03:04:05Z",
            }
        ],
        "token_signing_keys": [],
        "login": "bob",
        "user_mode": "ok",
    }

    def _respond(keys: List[Dict[str, Any]]) -> web.Response:
        mode = behavior["mode"]
        if mode == "ok":
            return web.json_response(keys)
        if mode == "notfound":
            return web.json_response({"message": "Not Found"}, status=404)
        if mode == "ratelimited":
            return web.json_response({"message": "rate limited"}, status=403)
        if mode == "unauthorized":
            return web.json_response({"message": "Bad credentials"}, status=401)
        if mode == "error":
            return web.json_response({"message": "boom"}, status=500)
        return web.Response(
            text="<html>not json</html>", status=200, content_type="text/html"
        )

    async def user_signing_keys(request: web.Request) -> web.Response:
        log.append(
            {
                "path": request.path,
                "headers": dict(request.headers),
                "query": dict(request.query),
            }
        )
        return _respond(behavior["signing_keys"])

    async def token_signing_keys(request: web.Request) -> web.Response:
        log.append(
            {
                "path": request.path,
                "headers": dict(request.headers),
                "query": dict(request.query),
            }
        )
        return _respond(behavior["token_signing_keys"])

    async def user_handler(request: web.Request) -> web.Response:
        log.append(
            {
                "path": request.path,
                "headers": dict(request.headers),
                "query": dict(request.query),
            }
        )
        if behavior["user_mode"] == "ok":
            return web.json_response({"login": behavior["login"]})
        return web.json_response({"message": "Bad credentials"}, status=401)

    app = web.Application()
    app.router.add_get("/users/{user}/ssh_signing_keys", user_signing_keys)
    app.router.add_get("/user/ssh_signing_keys", token_signing_keys)
    app.router.add_get("/user", user_handler)
    server = TestServer(app)
    server.requests_log = log  # type: ignore[attr-defined]
    server.behavior = behavior  # type: ignore[attr-defined]
    server.providers = []  # type: ignore[attr-defined]
    await server.start_server()
    try:
        yield server
    finally:
        for provider in server.providers:  # type: ignore[attr-defined]
            await provider.cleanup()
        await server.close()


def _provider(server: TestServer, token: Optional[str] = None) -> GitHubProvider:
    provider = GitHubProvider(
        timeout=5, concurrency=2, api_token=token, show_progress=False
    )
    provider.api_base_url = str(server.make_url("/")).rstrip("/")
    server.providers.append(provider)  # type: ignore[attr-defined]
    return provider


class TestSigningKeyCheckOverHttp:
    async def test_match_by_username_ignores_comment(self, github_signing_server):
        provider = _provider(github_signing_server)
        result = await provider.check_signing_key(
            f"{SIGNING_KEY} anant@laptop", username="alice"
        )

        assert result["checked"] is True
        assert result["is_signing_key"] is True
        assert result["username"] == "alice"
        assert result["source"] == "public"
        assert result["error"] is None
        assert result["matches"] == [
            {
                "id": 42,
                "title": "laptop",
                "created_at": "2026-01-02T03:04:05Z",
            }
        ]
        request = github_signing_server.requests_log[0]
        assert request["path"] == "/users/alice/ssh_signing_keys"
        assert request["query"] == {"per_page": "100"}
        assert request["headers"]["User-Agent"] == "KeyChecker/1.0.0"
        assert request["headers"]["Accept"] == "application/vnd.github.v3+json"
        assert "Authorization" not in request["headers"]

    async def test_no_match_is_a_definitive_answer(self, github_signing_server):
        provider = _provider(github_signing_server)
        result = await provider.check_signing_key(OTHER_KEY, username="alice")

        assert result["checked"] is True
        assert result["is_signing_key"] is False
        assert result["matches"] == []
        assert result["error"] is None

    async def test_non_dict_and_keyless_entries_ignored(self, github_signing_server):
        github_signing_server.behavior["signing_keys"] = [
            "junk",
            {"id": 1},
            {"id": 2, "key": "", "title": "empty"},
            {"id": 3, "key": OTHER_KEY, "title": "other"},
        ]
        provider = _provider(github_signing_server)
        result = await provider.check_signing_key(SIGNING_KEY, username="alice")

        assert result["checked"] is True
        assert result["is_signing_key"] is False

    async def test_no_username_and_no_token_reports_guidance(self):
        provider = GitHubProvider(show_progress=False)
        result = await provider.check_signing_key(SIGNING_KEY)

        assert result["checked"] is False
        assert result["is_signing_key"] is None
        assert "--github-user" in result["error"]
        assert "--github-token" in result["error"]

    async def test_missing_public_key_short_circuits(self, github_signing_server):
        provider = _provider(github_signing_server)
        result = await provider.check_signing_key("", username="alice")

        assert result["checked"] is False
        assert result["is_signing_key"] is None
        assert result["error"] == "No public key available to check"
        assert github_signing_server.requests_log == []

    async def test_user_not_found_is_not_a_definitive_no(self, github_signing_server):
        github_signing_server.behavior["mode"] = "notfound"
        provider = _provider(github_signing_server)
        result = await provider.check_signing_key(SIGNING_KEY, username="ghost")

        assert result["checked"] is False
        assert result["is_signing_key"] is None
        assert result["error"] == "GitHub user not found: ghost"

    async def test_rate_limit_is_reported_honestly(self, github_signing_server):
        github_signing_server.behavior["mode"] = "ratelimited"
        provider = _provider(github_signing_server)
        result = await provider.check_signing_key(SIGNING_KEY, username="alice")

        assert result["checked"] is False
        assert "rate limited" in result["error"]

    async def test_401_mentions_invalid_token(self, github_signing_server):
        github_signing_server.behavior["mode"] = "unauthorized"
        provider = _provider(github_signing_server)
        result = await provider.check_signing_key(SIGNING_KEY, username="alice")

        assert result["checked"] is False
        assert "401" in result["error"]

    async def test_500_and_bad_json_are_errors(self, github_signing_server):
        provider = _provider(github_signing_server)

        github_signing_server.behavior["mode"] = "error"
        result = await provider.check_signing_key(SIGNING_KEY, username="alice")
        assert result["checked"] is False
        assert result["error"] == "GitHub API returned HTTP 500"

        github_signing_server.behavior["mode"] = "badjson"
        result = await provider.check_signing_key(SIGNING_KEY, username="alice")
        assert result["checked"] is False
        assert result["error"] == "invalid JSON response"

    async def test_network_failure_is_reported(self):
        provider = GitHubProvider(timeout=1, show_progress=False)
        provider.api_base_url = f"http://127.0.0.1:{_closed_port()}"
        result = await provider.check_signing_key(SIGNING_KEY, username="alice")

        assert result["checked"] is False
        assert result["is_signing_key"] is None
        assert result["error"].startswith("request failed:")
        await provider.cleanup()

    async def test_token_resolves_login_then_uses_public_endpoint(
        self, github_signing_server
    ):
        provider = _provider(github_signing_server, token="t-123")
        result = await provider.check_signing_key(SIGNING_KEY)

        assert result["checked"] is True
        assert result["is_signing_key"] is True
        assert result["username"] == "bob"
        assert result["source"] == "public"
        log = github_signing_server.requests_log
        assert [r["path"] for r in log] == [
            "/user",
            "/users/bob/ssh_signing_keys",
        ]
        for request in log:
            assert request["headers"]["Authorization"] == "token t-123"

    async def test_token_falls_back_to_authenticated_endpoint(
        self, github_signing_server
    ):
        github_signing_server.behavior["user_mode"] = "unauthorized"
        github_signing_server.behavior["token_signing_keys"] = [
            {
                "id": 7,
                "key": SIGNING_KEY,
                "title": "ci",
                "created_at": "2026-02-02T00:00:00Z",
            }
        ]
        provider = _provider(github_signing_server, token="t-123")
        result = await provider.check_signing_key(SIGNING_KEY)

        assert result["checked"] is True
        assert result["is_signing_key"] is True
        assert result["username"] is None
        assert result["source"] == "token"
        assert result["matches"][0]["title"] == "ci"
        assert [r["path"] for r in github_signing_server.requests_log] == [
            "/user",
            "/user/ssh_signing_keys",
        ]

    async def test_username_arg_wins_over_token_resolution(self, github_signing_server):
        provider = _provider(github_signing_server, token="t-123")
        result = await provider.check_signing_key(SIGNING_KEY, username="alice")

        assert result["username"] == "alice"
        assert [r["path"] for r in github_signing_server.requests_log] == [
            "/users/alice/ssh_signing_keys"
        ]

    async def test_enterprise_does_not_use_github_com_check(self):
        provider = GitHubEnterpriseProvider("ghe.example.com", show_progress=False)
        result = await provider.check_signing_key(SIGNING_KEY, username="alice")

        assert result["checked"] is False
        assert result["is_signing_key"] is None
        assert "not supported" in result["error"]


class TestSigningKeyFormatting:
    def _fmt(self) -> OutputFormatter:
        return OutputFormatter(no_banner=True, verbose=False)

    def test_match_line(self):
        result = {
            "checked": True,
            "is_signing_key": True,
            "username": "alice",
            "matches": [
                {
                    "id": 42,
                    "title": "laptop",
                    "created_at": "2026-01-02T03:04:05Z",
                }
            ],
            "source": "public",
            "error": None,
        }
        assert self._fmt().format_github_signing_key(result) == (
            "\nGitHub Commit Signing:\n"
            "- Signing key: ✅ match — 'laptop' (id 42, added 2026-01-02T03:04:05Z) "
            "(account: alice)"
        )

    def test_multiple_matches_one_line_each(self):
        result = {
            "checked": True,
            "is_signing_key": True,
            "username": "alice",
            "matches": [
                {"id": 1, "title": "a", "created_at": None},
                {"id": None, "title": None, "created_at": None},
            ],
            "source": "public",
            "error": None,
        }
        assert self._fmt().format_github_signing_key(result) == (
            "\nGitHub Commit Signing:\n"
            "- Signing key: ✅ match — 'a' (id 1) (account: alice)\n"
            "- Signing key: ✅ match — 'untitled' (account: alice)"
        )

    def test_no_match_line(self):
        result = {
            "checked": True,
            "is_signing_key": False,
            "username": "alice",
            "matches": [],
            "source": "public",
            "error": None,
        }
        assert self._fmt().format_github_signing_key(result) == (
            "\nGitHub Commit Signing:\n"
            "- Signing key: ❌ not registered as a commit-signing key "
            "(account: alice)"
        )

    def test_token_account_label_and_not_checked_line(self):
        not_checked: Dict[str, Any] = {
            "checked": False,
            "is_signing_key": None,
            "username": None,
            "matches": [],
            "source": None,
            "error": "no GitHub username discovered; pass --github-user",
        }
        assert self._fmt().format_github_signing_key(not_checked) == (
            "\nGitHub Commit Signing:\n"
            "- Signing key: ⚠️  not checked — no GitHub username discovered; "
            "pass --github-user"
        )


class _FakeSigningProvider(BaseGitProvider):
    """GitHub stand-in with a canned validation + signing-key result."""

    def __init__(self, validation: Dict[str, Any], signing: Dict[str, Any]):
        config = ServerConfig(
            name="github", hostname="github.example.invalid", port=22, username="git"
        )
        super().__init__(config, timeout=5, concurrency=2, show_progress=False)
        self.validation = validation
        self.signing = signing
        self.calls: List[Dict[str, Any]] = []

    async def validate_key(self, private_key_path: str) -> Dict[str, Any]:
        return dict(self.validation)

    async def identify_user(self, private_key_path: str) -> Any:
        return self.validation.get("username")

    async def discover_organizations(self, private_key_path: str, username: str):
        return []

    async def test_repository_access(
        self, private_key_path: str, owner: str, repo_name: str
    ) -> bool:
        return False

    async def check_signing_key(
        self, public_key: str, username: Optional[str] = None
    ) -> Dict[str, Any]:
        self.calls.append({"public_key": public_key, "username": username})
        return dict(self.signing)


class TestSigningKeyCli:
    @staticmethod
    def _patch_validator(monkeypatch, providers: Dict[str, Any]) -> None:
        original_init = cli.ServerValidator.__init__

        def patched_init(self, *args: Any, **kwargs: Any) -> None:
            original_init(self, *args, **kwargs)
            self.providers.update(providers)

        monkeypatch.setattr(cli.ServerValidator, "__init__", patched_init)

    def _run(self, monkeypatch, argv: List[str]) -> int:
        monkeypatch.setattr("sys.argv", ["keychecker"] + argv)
        return cli.main()

    def _signed_in_validation(self) -> Dict[str, Any]:
        return {
            "reachable": True,
            "authenticated": True,
            "username": "alice",
            "banner": "Hi alice! You've successfully authenticated.",
            "error": None,
        }

    def _signing_result(self, match: bool = True) -> Dict[str, Any]:
        return {
            "checked": True,
            "is_signing_key": match,
            "username": "alice",
            "matches": (
                [
                    {
                        "id": 42,
                        "title": "laptop",
                        "created_at": "2026-01-02T03:04:05Z",
                    }
                ]
                if match
                else []
            ),
            "source": "public",
            "error": None,
        }

    def test_json_and_human_output_include_signing_check(
        self, tmp_path, monkeypatch, capsys, ed25519_key_file
    ):
        fake = _FakeSigningProvider(
            self._signed_in_validation(), self._signing_result()
        )
        self._patch_validator(monkeypatch, {"github": fake})
        out = tmp_path / "summary.json"

        code = self._run(
            monkeypatch,
            [
                ed25519_key_file,
                "--validate",
                "github",
                "--json",
                str(out),
                "--no-banner",
                "--no-progress",
            ],
        )

        assert code == 0
        assert fake.calls[0]["username"] == "alice"
        assert fake.calls[0]["public_key"].startswith("ssh-ed25519 ")
        doc = json.loads(out.read_text())
        assert doc["github_signing_key"]["checked"] is True
        assert doc["github_signing_key"]["is_signing_key"] is True
        assert doc["github_signing_key"]["matches"][0]["title"] == "laptop"
        captured = capsys.readouterr()
        assert "GitHub Commit Signing:" in captured.out
        assert "Signing key: ✅ match — 'laptop'" in captured.out

    def test_signing_only_key_uses_github_user_flag(
        self, tmp_path, monkeypatch, ed25519_key_file
    ):
        denied = {
            "reachable": True,
            "authenticated": False,
            "username": None,
            "banner": "Permission denied (publickey).",
            "error": "Authentication failed - key not authorized",
        }
        fake = _FakeSigningProvider(denied, self._signing_result())
        self._patch_validator(monkeypatch, {"github": fake})
        out = tmp_path / "summary.json"

        self._run(
            monkeypatch,
            [
                ed25519_key_file,
                "--validate",
                "github",
                "--github-user",
                "alice",
                "--json",
                str(out),
                "--no-banner",
                "--no-progress",
            ],
        )

        assert fake.calls[0]["username"] == "alice"
        doc = json.loads(out.read_text())
        assert doc["github_signing_key"]["is_signing_key"] is True

    def test_check_skipped_when_github_not_validated(
        self, tmp_path, monkeypatch, ed25519_key_file
    ):
        fake = _FakeSigningProvider(
            self._signed_in_validation(), self._signing_result()
        )
        self._patch_validator(monkeypatch, {"gitlab": fake})
        out = tmp_path / "summary.json"

        self._run(
            monkeypatch,
            [
                ed25519_key_file,
                "--validate",
                "gitlab",
                "--json",
                str(out),
                "--no-banner",
                "--no-progress",
            ],
        )

        assert fake.calls == []
        doc = json.loads(out.read_text())
        assert doc["github_signing_key"] is None

    def test_provider_without_check_capability_leaves_field_none(
        self, tmp_path, monkeypatch, ed25519_key_file
    ):
        class _NoCheckProvider(_FakeSigningProvider):
            check_signing_key = None  # type: ignore[assignment]

        fake = _NoCheckProvider(self._signed_in_validation(), self._signing_result())
        self._patch_validator(monkeypatch, {"github": fake})
        out = tmp_path / "summary.json"

        self._run(
            monkeypatch,
            [
                ed25519_key_file,
                "--validate",
                "github",
                "--json",
                str(out),
                "--no-banner",
                "--no-progress",
            ],
        )

        doc = json.loads(out.read_text())
        assert doc["github_signing_key"] is None

    def test_github_user_requires_validation(self, tmp_path):
        key = tmp_path / "k"
        key.write_text("x")
        args = create_parser().parse_args(
            [str(key), "--no-validate", "--github-user", "alice"]
        )
        with pytest.raises(SystemExit) as exc:
            validate_args(args)
        assert exc.value.code == 1

    @pytest.mark.parametrize("value", ["bad-", "has space", "a" * 40, ""])
    def test_invalid_github_user_rejected(self, tmp_path, value):
        key = tmp_path / "k"
        key.write_text("x")
        args = create_parser().parse_args([str(key), "--github-user", value])
        with pytest.raises(SystemExit) as exc:
            validate_args(args)
        assert exc.value.code == 1

    def test_leading_hyphen_github_user_rejected(self, tmp_path):
        key = tmp_path / "k"
        key.write_text("x")
        args = create_parser().parse_args([str(key), "--github-user=-bad"])
        with pytest.raises(SystemExit) as exc:
            validate_args(args)
        assert exc.value.code == 1

    def test_valid_github_user_accepted(self, tmp_path):
        key = tmp_path / "k"
        key.write_text("x")
        args = create_parser().parse_args([str(key), "--github-user", "alice-123"])
        validate_args(args)
        assert args.github_user == "alice-123"
