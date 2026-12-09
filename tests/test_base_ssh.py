"""
BaseGitProvider SSH-invocation internals (PLAN 3.3).

Covers the macOS-only UseKeychain option branch in _run_ssh_command and
_run_git_ls_remote's GIT_SSH_COMMAND construction — the parts of base.py
the provider tests fake out.
"""

import asyncio
import shlex
from typing import Any, Dict

import pytest

from keychecker.plugins import base as base_mod
from keychecker.plugins.base import BaseGitProvider, ServerConfig


class _MinimalProvider(BaseGitProvider):
    """Concrete provider exposing the base-class SSH helpers."""

    def __init__(self):
        config = ServerConfig(
            name="test", hostname="box.example.net", port=22, username="git"
        )
        super().__init__(config, timeout=5, concurrency=2, show_progress=False)

    async def validate_key(self, private_key_path):
        raise NotImplementedError

    async def identify_user(self, private_key_path):
        raise NotImplementedError

    async def discover_organizations(self, private_key_path, username):
        raise NotImplementedError

    async def test_repository_access(self, private_key_path, owner, repo_name):
        raise NotImplementedError


@pytest.fixture
def provider():
    return _MinimalProvider()


class TestRunSshCommandArgv:
    def _capture_exec(self, monkeypatch, provider):
        captured: Dict[str, Any] = {}

        async def fake_exec(*cmd, **kwargs):
            captured["cmd"] = list(cmd)

            class FakeProc:
                returncode = 0

                async def communicate(self):
                    return b"", b""

            return FakeProc()

        monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_exec)
        return captured

    def test_base_argv_core_options(self, monkeypatch, provider):
        captured = self._capture_exec(monkeypatch, provider)
        provider._run_ssh_command  # noqa: B018 — attribute exists
        argv_result = asyncio.run(provider._run_ssh_command("k"))
        assert argv_result == (0, "", "")
        cmd = captured["cmd"]
        assert cmd[:2] == ["ssh", "-i"]
        assert "git@box.example.net" in cmd
        assert "StrictHostKeyChecking=no" in cmd
        assert "UserKnownHostsFile=/dev/null" in cmd
        assert "BatchMode=yes" in cmd
        assert "ConnectTimeout=5" in cmd

    def test_usekeychain_emitted_only_on_macos(self, monkeypatch, provider):
        captured = self._capture_exec(monkeypatch, provider)
        monkeypatch.setattr(base_mod, "_IS_MACOS", True)
        asyncio.run(provider._run_ssh_command("k"))
        assert "UseKeychain=no" in captured["cmd"]

    def test_usekeychain_omitted_on_linux(self, monkeypatch, provider):
        captured = self._capture_exec(monkeypatch, provider)
        monkeypatch.setattr(base_mod, "_IS_MACOS", False)
        asyncio.run(provider._run_ssh_command("k"))
        assert "UseKeychain=no" not in captured["cmd"]

    def test_custom_port_appends_p_flag(self, monkeypatch):
        provider = _MinimalProvider()
        provider.config.port = 2222
        captured = self._capture_exec(monkeypatch, provider)
        asyncio.run(provider._run_ssh_command("k"))
        cmd = captured["cmd"]
        assert "-p" in cmd
        assert cmd[cmd.index("-p") + 1] == "2222"

    def test_remote_command_appended(self, monkeypatch, provider):
        captured = self._capture_exec(monkeypatch, provider)
        asyncio.run(provider._run_ssh_command("k", command="git-upload-pack x"))
        assert "git-upload-pack x" in captured["cmd"]

    def test_timeout_returns_minus_one(self, monkeypatch, provider):
        provider.timeout = 1  # keep the wait_for window short (timeout*2)

        async def slow_exec(*cmd, **kwargs):
            class SlowProc:
                async def communicate(self):
                    await asyncio.sleep(30)

            return SlowProc()

        monkeypatch.setattr(asyncio, "create_subprocess_exec", slow_exec)
        result = asyncio.run(provider._run_ssh_command("k"))
        assert result[0] == -1
        assert "timeout" in result[2].lower()


class TestGitLsRemoteEnv:
    def _capture_exec(self, monkeypatch, provider):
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

    def test_git_invocation_shape(self, monkeypatch, provider):
        captured = self._capture_exec(monkeypatch, provider)
        assert asyncio.run(
            provider._run_git_ls_remote("k", "git@box.example.net:acme/x.git")
        )
        assert captured["cmd"][:3] == [
            "git",
            "ls-remote",
            "git@box.example.net:acme/x.git",
        ]

    def test_ssh_command_contains_quoted_path_and_no_known_hosts_write(
        self, monkeypatch, provider
    ):
        captured = self._capture_exec(monkeypatch, provider)
        asyncio.run(provider._run_git_ls_remote("k", "git@box.example.net:acme/x.git"))
        ssh_cmd = captured["env"]["GIT_SSH_COMMAND"]
        argv = shlex.split(ssh_cmd)
        assert argv[argv.index("-i") + 1] == "k"
        assert "StrictHostKeyChecking=no" in ssh_cmd
        assert "UserKnownHostsFile=/dev/null" in ssh_cmd

    def test_usekeychain_in_git_ssh_command_only_on_macos(self, monkeypatch, provider):
        captured = self._capture_exec(monkeypatch, provider)
        monkeypatch.setattr(base_mod, "_IS_MACOS", True)
        asyncio.run(provider._run_git_ls_remote("k", "git@box.example.net:acme/x.git"))
        assert "UseKeychain=no" in captured["env"]["GIT_SSH_COMMAND"]

        monkeypatch.setattr(base_mod, "_IS_MACOS", False)
        asyncio.run(provider._run_git_ls_remote("k", "git@box.example.net:acme/x.git"))
        assert "UseKeychain=no" not in captured["env"]["GIT_SSH_COMMAND"]

    def test_failure_returns_false(self, monkeypatch, provider):
        async def boom(*cmd, **kwargs):
            raise RuntimeError("git missing")

        monkeypatch.setattr(asyncio, "create_subprocess_exec", boom)
        assert not asyncio.run(
            provider._run_git_ls_remote("k", "git@box.example.net:acme/x.git")
        )
