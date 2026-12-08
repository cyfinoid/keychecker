"""
End-to-end tests against a real loopback OpenSSH server.

This is the tier the hermetic suite lacks: every other provider/CLI test
monkeypatches ``asyncio.create_subprocess_exec``, so the code paths that
actually spawn ``ssh`` / ``git`` — argv construction meeting a real
OpenSSH client, the public-key handshake, GitHub-style "success banner
but exit 1" responses, real ``git ls-remote`` transport — were never
exercised. Here they run against a genuine sshd started by
``tests/sshd_server.py`` on 127.0.0.1.

Still hermetic (CONTRIBUTING.md): nothing leaves localhost. The tier
skips with a reason when sshd is unavailable or the platform is not
linux; ``tests/test_sshd_server_helper.py`` covers that gating logic
without needing sshd at all.
"""

import asyncio
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict

import pytest

from keychecker.cli import main as cli_main
from keychecker.plugins.github import GitHubEnterpriseProvider
from keychecker.plugins.generic import GenericSSHProvider
from tests.sshd_server import (
    LoopbackSSHD,
    _free_port,
    banner_script,
    git_service_script,
    seed_bare_repo,
    sshd_skip_reason,
)

pytestmark = [
    pytest.mark.e2e,
]

_skip_reason = sshd_skip_reason()
if _skip_reason:
    pytestmark.append(pytest.mark.skip(reason=_skip_reason))

REPO_ROOT = Path(__file__).resolve().parent.parent


def _start_or_skip(root, force_command_script) -> "LoopbackSSHD":
    """Start LoopbackSSHD, skipping with sshd's own message when the
    environment can't host it (e.g. missing privilege-separation dir on
    exotic containers) — CONTRIBUTING promises a reasoned skip, not an
    error, for machines without a usable sshd."""
    try:
        return LoopbackSSHD.start(root, force_command_script)
    except RuntimeError as exc:
        pytest.skip(f"loopback sshd could not start: {exc}")


@pytest.fixture(scope="module")
def banner_sshd(tmp_path_factory):
    """Loopback sshd serving a GitHub-style greeting (stderr + exit 1)."""
    server = _start_or_skip(
        tmp_path_factory.mktemp("e2e-banner"),
        banner_script("e2euser", exit_code=1),
    )
    yield server
    server.stop()


@pytest.fixture(scope="module")
def git_sshd(tmp_path_factory):
    """Loopback sshd emulating a one-repository git server."""
    root = tmp_path_factory.mktemp("e2e-git")
    bare = seed_bare_repo(root / "served.git")
    server = _start_or_skip(root, git_service_script(bare, "realrepo"))
    yield server
    server.stop()


def _enterprise_provider(server: LoopbackSSHD, timeout: int = 5):
    """GitHub-banner provider pointed at the loopback sshd.

    ``GitHubEnterpriseProvider`` is the custom-target shape of the
    GitHub provider (``--server github@host:port``) and inherits the
    exact banner classification github.com uses.
    """
    return GitHubEnterpriseProvider(
        hostname="127.0.0.1",
        port=server.port,
        username=server.username,
        timeout=timeout,
        show_progress=False,
    )


class TestRealSshValidation:
    """validate_key() through the real ssh client against real sshd."""

    def test_authorized_key_success_banner_with_exit_1(self, banner_sshd):
        # GitHub greets with success and exits 1 — the faked tests hardcode
        # (exit_code, stdout, stderr) tuples, so this real-world shape (a
        # non-zero exit that is NOT a failure) has never hit the decision
        # tree through a real client before.
        provider = _enterprise_provider(banner_sshd)
        result = asyncio.run(provider.validate_key(str(banner_sshd.key_path)))

        assert result["reachable"] is True
        assert result["authenticated"] is True
        assert result["username"] == "e2euser"
        assert result["error"] is None
        assert "successfully authenticated" in result["banner"]
        assert "Hi e2euser!" in result["banner"]

    def test_unauthorized_key_classified_as_denied(self, banner_sshd):
        provider = _enterprise_provider(banner_sshd)
        result = asyncio.run(provider.validate_key(str(banner_sshd.wrong_key_path)))

        assert result["reachable"] is True
        assert result["authenticated"] is False
        assert result["username"] is None
        assert result["error"] == "Authentication failed - key not authorized"
        # The real client's stderr carries the standard OpenSSH denial.
        assert "permission denied" in result["banner"].lower()

    def test_closed_port_classified_as_unreachable(self, banner_sshd):
        provider = _enterprise_provider(banner_sshd)
        provider.config.port = _free_port()

        result = asyncio.run(provider.validate_key(str(banner_sshd.key_path)))

        assert result["reachable"] is False
        assert result["authenticated"] is False
        assert result["error"].startswith("Connection failed")
        assert "connection refused" in result["banner"].lower()

    def test_identify_user_returns_banner_username(self, banner_sshd):
        provider = _enterprise_provider(banner_sshd)
        assert (
            asyncio.run(provider.identify_user(str(banner_sshd.key_path))) == "e2euser"
        )


class TestRealGitLsRemote:
    """test_repository_access() through the real git + ssh transport."""

    def test_accessible_repo_succeeds(self, git_sshd):
        provider = GenericSSHProvider(
            hostname="127.0.0.1",
            port=git_sshd.port,
            username=git_sshd.username,
            timeout=5,
            show_progress=False,
        )
        assert asyncio.run(
            provider.test_repository_access(str(git_sshd.key_path), "acme", "realrepo")
        )

    def test_unauthorized_key_fails(self, git_sshd):
        provider = GenericSSHProvider(
            hostname="127.0.0.1",
            port=git_sshd.port,
            username=git_sshd.username,
            timeout=5,
            show_progress=False,
        )
        assert not asyncio.run(
            provider.test_repository_access(
                str(git_sshd.wrong_key_path), "acme", "realrepo"
            )
        )

    def test_missing_repo_fails(self, git_sshd):
        # The ForceCommand serves only "realrepo"; anything else is
        # refused (exit 128) the way an invisible repo is.
        provider = GenericSSHProvider(
            hostname="127.0.0.1",
            port=git_sshd.port,
            username=git_sshd.username,
            timeout=5,
            show_progress=False,
        )
        assert not asyncio.run(
            provider.test_repository_access(str(git_sshd.key_path), "acme", "missing")
        )

    def test_discover_repositories_end_to_end(self, git_sshd):
        # The full discovery use case: username identification fails
        # (the git server refuses plain connections), so discovery falls
        # back to the manual org and probes repos over real ssh.
        provider = GenericSSHProvider(
            hostname="127.0.0.1",
            port=git_sshd.port,
            username=git_sshd.username,
            timeout=5,
            show_progress=False,
        )
        results = asyncio.run(
            provider.discover_repositories(
                str(git_sshd.key_path),
                ["realrepo", "missing"],
                manual_orgs=["acme"],
                discover_via_api=False,
            )
        )

        assert results["username"] is None
        assert results["manual_organizations"] == ["acme"]
        found = [r["full_name"] for r in results["accessible_repositories"]]
        assert found == ["acme/realrepo"]
        assert results["failed_attempts"] == 1
        assert results["total_attempts"] == 2
        assert results["errors"] == []
        repo = results["accessible_repositories"][0]
        assert repo["type"] == "organization"
        assert repo["url"] == (
            f"ssh://{git_sshd.username}@127.0.0.1:{git_sshd.port}/acme/realrepo.git"
        )


class TestCliEndToEnd:
    """Full CLI use case in a separate process: argv → sshd → JSON."""

    def _run_cli(self, *argv: str) -> "subprocess.CompletedProcess[bytes]":
        env = dict(os.environ)
        env["PYTHONPATH"] = str(REPO_ROOT) + os.pathsep + env.get("PYTHONPATH", "")
        return subprocess.run(
            [sys.executable, "-m", "keychecker", *argv],
            capture_output=True,
            env=env,
            cwd=str(REPO_ROOT),
            timeout=120,
        )

    def test_validate_custom_server_json_stdout(self, banner_sshd):
        proc = self._run_cli(
            str(banner_sshd.key_path),
            "--server",
            f"generic@127.0.0.1:{banner_sshd.port}",
            "--ssh-user",
            banner_sshd.username,
            "--json",
            "-",
            "--no-progress",
        )
        assert proc.returncode == 0, proc.stderr.decode()

        doc: Dict[str, Any] = json.loads(proc.stdout.decode())
        assert doc["input"] == str(banner_sshd.key_path)
        assert doc["key"]["algorithm"] == "ssh-ed25519"

        server_name = f"generic-127.0.0.1:{banner_sshd.port}"
        validation = doc["validation"][server_name]
        assert validation["reachable"] is True
        assert validation["authenticated"] is True
        assert validation["username"] == "e2euser"
        assert validation["error"] is None

    def test_validate_denied_key_json_stdout(self, banner_sshd):
        proc = self._run_cli(
            str(banner_sshd.wrong_key_path),
            "--server",
            f"generic@127.0.0.1:{banner_sshd.port}",
            "--ssh-user",
            banner_sshd.username,
            "--json",
            "-",
            "--no-progress",
        )
        assert proc.returncode == 0

        doc = json.loads(proc.stdout.decode())
        server_name = f"generic-127.0.0.1:{banner_sshd.port}"
        validation = doc["validation"][server_name]
        assert validation["authenticated"] is False
        assert validation["error"] == "Authentication failed - key not authorized"

    def test_in_process_cli_custom_server(self, banner_sshd, capsys, monkeypatch):
        # Same use case through cli.main() in-process, asserting the
        # exit-code contract the packaging entry point relies on.
        monkeypatch.setattr(
            sys,
            "argv",
            [
                "keychecker",
                str(banner_sshd.key_path),
                "--server",
                f"generic@127.0.0.1:{banner_sshd.port}",
                "--ssh-user",
                banner_sshd.username,
                "--json",
                "-",
                "--no-progress",
            ],
        )
        exit_code = cli_main()
        assert exit_code == 0
        doc = json.loads(capsys.readouterr().out)
        server_name = f"generic-127.0.0.1:{banner_sshd.port}"
        assert doc["validation"][server_name]["authenticated"] is True
