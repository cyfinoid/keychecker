"""
Loopback-sshd helper logic (tests/sshd_server.py) — no sshd required.

The e2e tier in tests/test_e2e_sshd.py needs a real sshd binary and
gates on ``sshd_skip_reason()``. These tests cover the gating itself —
binary lookup (including the /usr/sbin fallback for PATHs without sbin),
the linux-only platform gate, and the ForceCommand script templates —
so the absence case (no openssh-server installed) is itself tested,
not silently untested (AGENTS.md hermeticity rule).
"""

import os
import posixpath
import stat
import sys

import pytest

import tests.sshd_server as sshd_server
from tests.sshd_server import (
    _SSHD_FALLBACK_PATHS,
    banner_script,
    find_sshd,
    git_service_script,
    sshd_skip_reason,
)


class TestFindSshd:
    def test_lookup_hit_is_returned(self):
        assert find_sshd(lookup=lambda name: f"/opt/{name}") == "/opt/sshd"

    def test_lookup_miss_without_fallbacks_returns_none(self, monkeypatch):
        monkeypatch.setattr(sshd_server, "_SSHD_FALLBACK_PATHS", [])
        assert find_sshd(lookup=lambda name: None) is None

    def test_sbin_fallback_covers_paths_missing_from_path(self, monkeypatch, tmp_path):
        # Debian/Ubuntu ship sshd in /usr/sbin, which is often absent
        # from non-root PATHs; the fallback list must find it.
        candidate = tmp_path / "sshd"
        candidate.write_text("#!/bin/sh\n")
        candidate.chmod(0o755)
        monkeypatch.setattr(sshd_server, "_SSHD_FALLBACK_PATHS", [str(candidate)])
        assert find_sshd(lookup=lambda name: None) == str(candidate)

    @pytest.mark.skipif(
        sys.platform == "win32",
        reason=(
            "Windows has no POSIX exec bits: os.access(X_OK) reports every "
            "existing file as executable, so chmod-based skipping cannot be "
            "exercised there (the injected-check tests below cover the skip "
            "logic on every platform)"
        ),
    )
    def test_fallback_skips_non_executable_files(self, monkeypatch, tmp_path):
        candidate = tmp_path / "sshd"
        candidate.write_text("data")
        candidate.chmod(stat.S_IRUSR)  # readable, not executable
        monkeypatch.setattr(sshd_server, "_SSHD_FALLBACK_PATHS", [str(candidate)])
        assert find_sshd(lookup=lambda name: None) is None

    def test_fallback_skips_paths_failing_injected_check(self, monkeypatch, tmp_path):
        # The skip logic itself must hold on every platform: an existing
        # fallback candidate that fails the (injectable) executability
        # check is skipped.
        candidate = tmp_path / "sshd"
        candidate.write_text("data")
        monkeypatch.setattr(sshd_server, "_SSHD_FALLBACK_PATHS", [str(candidate)])
        assert (
            find_sshd(
                lookup=lambda name: None,
                is_executable=lambda path: False,
            )
            is None
        )

    def test_injected_check_overrides_default_executability(
        self, monkeypatch, tmp_path
    ):
        # The injected check fully replaces os.access: a chmod-0o644 file
        # is returned when the injected check says it is executable. On
        # POSIX the default check would reject this file, proving the
        # seam is consulted; runs on Windows too.
        candidate = tmp_path / "sshd"
        candidate.write_text("data")
        candidate.chmod(stat.S_IRUSR)  # not executable by POSIX bits
        monkeypatch.setattr(sshd_server, "_SSHD_FALLBACK_PATHS", [str(candidate)])
        assert find_sshd(
            lookup=lambda name: None,
            is_executable=lambda path: True,
        ) == str(candidate)

    def test_default_lookup_used_when_not_injected(self, monkeypatch):
        # Prove the production path uses shutil.which against the real
        # module constant (injectable seam stays wired to the default).
        seen: dict = {}
        monkeypatch.setattr(
            sshd_server.shutil, "which", lambda name: seen.setdefault(name, "/x/sshd")
        )
        assert find_sshd() == "/x/sshd"
        assert seen == {"sshd": "/x/sshd"}

    def test_builtin_fallback_paths_are_absolute_sbin_locations(self):
        # POSIX constants by design: os.path is ntpath on Windows, and
        # Python 3.13+ ntpath.isabs() no longer reports drive-less
        # /paths as absolute — assert POSIX-absolute semantics instead.
        for path in _SSHD_FALLBACK_PATHS:
            assert posixpath.isabs(path)
            assert path.endswith("/sshd")


class TestSshdSkipReason:
    def test_non_linux_platform_skips(self, monkeypatch):
        monkeypatch.setattr(sshd_server.sys, "platform", "darwin")
        reason = sshd_skip_reason()
        assert reason is not None
        assert "linux-only" in reason

    def test_missing_binary_skips_on_linux(self, monkeypatch):
        monkeypatch.setattr(sshd_server.sys, "platform", "linux")
        monkeypatch.setattr(sshd_server, "find_sshd", lambda: None)
        reason = sshd_skip_reason()
        assert reason is not None
        assert "openssh-server" in reason

    def test_missing_client_tool_skips_on_linux(self, monkeypatch):
        # sshd alone is not enough: the tier also shells out to ssh,
        # ssh-keygen and git — each absence must produce its own reason.
        monkeypatch.setattr(sshd_server.sys, "platform", "linux")
        monkeypatch.setattr(sshd_server, "find_sshd", lambda: "/usr/sbin/sshd")
        monkeypatch.setattr(
            sshd_server.shutil,
            "which",
            lambda name: None if name == "git" else "/usr/bin/" + name,
        )
        reason = sshd_skip_reason()
        assert reason is not None
        assert "'git'" in reason

    def test_ready_environment_returns_none(self, monkeypatch):
        monkeypatch.setattr(sshd_server.sys, "platform", "linux")
        monkeypatch.setattr(sshd_server, "find_sshd", lambda: "/usr/sbin/sshd")
        monkeypatch.setattr(
            sshd_server.shutil,
            "which",
            lambda name: "/usr/bin/" + name,
        )
        assert sshd_skip_reason() is None


class TestStartGuard:
    def test_start_requires_sshd_binary(self, tmp_path, monkeypatch):
        # start() documents that callers guard with sshd_skip_reason();
        # a direct call without the binary must raise, not half-start.
        monkeypatch.setattr(sshd_server, "find_sshd", lambda: None)
        with pytest.raises(RuntimeError, match="sshd_skip_reason"):
            sshd_server.LoopbackSSHD.start(tmp_path, "#!/bin/sh\n")


class TestScriptTemplates:
    def test_banner_script_shape(self):
        script = banner_script("octocat", exit_code=1)
        lines = script.splitlines()
        assert lines[0] == "#!/bin/sh"
        # The greeting must be a SINGLE shell line (implicit concatenation
        # would have split it into two broken lines).
        greeting = [line for line in lines if "successfully authenticated" in line]
        assert len(greeting) == 1
        assert 'echo "Hi octocat!' in greeting[0]
        assert greeting[0].endswith(">&2")
        # Trailing "" element ends the script with a newline; exit is last.
        assert lines[-1] == "exit 1"

    def test_banner_script_exit_code_zero(self):
        script = banner_script("u", exit_code=0)
        assert "exit 0" in script

    def test_git_service_script_serves_named_repo_only(self, tmp_path):
        bare = tmp_path / "served.git"
        script = git_service_script(bare, "realrepo")
        assert 'case "$SSH_ORIGINAL_COMMAND" in' in script
        assert f'exec git-upload-pack "{bare}"' in script
        assert '*"realrepo"*' in script
        assert "exit 128 ;;" in script


class TestSeedBareRepo:
    @pytest.mark.skipif(
        not os.environ.get("KEYCHECKER_E2E_HELPER_GIT"),
        reason=(
            "exercises the real git CLI; covered transitively by the "
            "gated e2e tier (set KEYCHECKER_E2E_HELPER_GIT=1 to force)"
        ),
    )
    def test_seed_produces_a_ref(self, tmp_path):
        from tests.sshd_server import seed_bare_repo

        bare = seed_bare_repo(tmp_path / "served.git")
        assert (bare / "HEAD").exists()
        refs = os.listdir(bare / "refs" / "heads")
        assert refs, "seed commit must create at least one branch ref"
