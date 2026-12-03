"""
Provider unit tests with faked SSH/HTTP interactions.

Hermetic — no test performs a real network connection. This file starts the
Phase 3 safety net (PLAN): every provider's validate_key behavior and repo
URL construction gets exercised with faked command execution before the
Phase 4 architecture refactor touches the shared code paths.
"""

from typing import Any, Dict

from keychecker.plugins.azuredevops import AzureDevOpsProvider


def _capture_ls(monkeypatch, provider_cls, provider):
    """Monkeypatch _run_git_ls_remote to capture the repo URL it is given."""
    captured: Dict[str, Any] = {}

    async def fake_ls(self, private_key_path, repo_url):
        captured["url"] = repo_url
        return True

    monkeypatch.setattr(provider_cls, "_run_git_ls_remote", fake_ls)
    return captured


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
