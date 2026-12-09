"""
Loopback OpenSSH server helper for the end-to-end test tier.

The provider/CLI unit tests fake every external boundary. This module is
the opposite: it starts the REAL ``sshd`` binary on 127.0.0.1 at an
ephemeral port, running as the *current user* (no root, no system sshd
config touched), so ``tests/test_e2e_sshd.py`` can drive the real
``ssh`` and ``git ls-remote`` subprocesses that ``keychecker`` shells
out to in production.

Everything stays on localhost — this tier does not violate the
hermetic-suite rule in CONTRIBUTING.md; only ``tests/test_live_smoke.py``
(opts in via KEYCHECKER_LIVE_TESTS=1) ever leaves the machine.

Design notes:

- sshd is located via ``find_sshd``, whose lookup is injectable so the
  absence case (no openssh-server installed) tests cleanly (AGENTS.md
  hermeticity rule). Debian/Ubuntu put ``sshd`` in ``/usr/sbin``, which
  is often missing from a user's PATH, hence the fallback paths.
- The server is deliberately linux-only: macOS ships sshd but gates it
  behind Remote Login, and Windows' OpenSSH server wants an admin
  service. The CI ubuntu leg exercises the tier; other matrix legs skip.
- The ephemeral port is reserved with the bind(0)-then-close trick. The
  tiny race (another process grabbing the port before sshd binds) is
  acceptable for tests; a startup-poll failure surfaces the sshd log.
"""

import getpass
import os
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path
from typing import Callable, List, Optional

# Common sbin locations for sshd when /usr/sbin is missing from PATH.
_SSHD_FALLBACK_PATHS: List[str] = [
    "/usr/sbin/sshd",
    "/usr/local/sbin/sshd",
    "/sbin/sshd",
]


def _is_executable(path: str) -> bool:
    return os.access(path, os.X_OK)


def find_sshd(
    lookup: Optional[Callable[[str], Optional[str]]] = None,
    is_executable: Optional[Callable[[str], bool]] = None,
) -> Optional[str]:
    """Return the path to an sshd binary, or ``None`` when absent.

    ``lookup`` defaults to ``shutil.which`` and is injectable so tests
    can simulate both presence and absence without depending on the
    host's installed tools. ``is_executable`` defaults to
    ``os.access(path, os.X_OK)`` and guards the fallback paths against
    non-executable look-alikes; it is injectable because Windows has no
    POSIX exec bits (``os.access`` reports every existing file as
    executable there), so the skip behaviour cannot be exercised via
    ``chmod`` on Windows.
    """
    lookup = lookup or shutil.which
    is_executable = is_executable or _is_executable
    found = lookup("sshd")
    if found:
        return found
    for candidate in _SSHD_FALLBACK_PATHS:
        if os.path.isfile(candidate) and is_executable(candidate):
            return candidate
    return None


def sshd_skip_reason() -> Optional[str]:
    """Reason the loopback-sshd e2e tier must skip, or ``None`` to run."""
    if sys.platform != "linux":
        return f"loopback sshd e2e tier is linux-only (platform is {sys.platform})"
    if not find_sshd():
        return "no sshd binary found (install openssh-server to run the e2e tier)"
    # The tier drives real `ssh`, `ssh-keygen` (fixture keygen) and `git`
    # subprocesses; a box with sshd but without the client tools would
    # ERROR mid-fixture instead of skipping with a reason.
    for tool in ("ssh", "ssh-keygen", "git"):
        if not shutil.which(tool):
            return f"no {tool!r} binary found (required by the e2e tier)"
    return None


def _free_port() -> int:
    """Reserve an ephemeral TCP port on 127.0.0.1 via bind(0)-then-close."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def banner_script(username: str, exit_code: int) -> str:
    """Shell script served as the sshd ForceCommand for banner tests.

    Mimics a git host greeting: the banner lands on stderr (where real
    git servers print it) and the session exits non-zero the way GitHub
    does — the exact real-world shape (success banner + exit 1) the
    faked provider tests cannot produce.
    """
    return "\n".join(
        [
            "#!/bin/sh",
            "# keychecker e2e: emit a GitHub-style greeting, exit like GitHub.",
            (
                f"echo \"Hi {username}! You've successfully authenticated, "
                'but KEYCHECKER-E2E does not provide shell access." >&2'
            ),
            f"exit {exit_code}",
            "",
        ]
    )


def git_service_script(bare_repo: Path, served_name: str) -> str:
    """Shell script served as the sshd ForceCommand for git-protocol tests.

    Emulates a git server hosting exactly one bare repository: any
    ``git-upload-pack`` request whose path mentions ``served_name`` is
    served from ``bare_repo``; everything else (including the plain
    connection test ``keychecker`` makes before ``git ls-remote``) is
    refused the way a missing/unauthorized repository is.
    """
    bare = str(bare_repo)
    return "\n".join(
        [
            "#!/bin/sh",
            "# keychecker e2e: single-repo git server emulation.",
            'case "$SSH_ORIGINAL_COMMAND" in',
            f'  git-upload-pack*"{served_name}"*)',
            f'    exec git-upload-pack "{bare}" ;;',
            "  *)",
            '    echo "keychecker-e2e: $SSH_ORIGINAL_COMMAND: '
            'repository not found" >&2',
            "    exit 128 ;;",
            "esac",
            "",
        ]
    )


def seed_bare_repo(bare_repo: Path) -> Path:
    """Create a bare git repository at ``bare_repo`` holding one commit.

    ``git ls-remote`` needs at least one ref to advertise; an empty bare
    repo answers successfully but with no refs, which is fine for the
    provider (it only inspects the exit code) — the seed commit makes
    the fixture additionally assertable and mirrors a real repo.
    """
    bare_repo.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["git", "init", "--bare", "--quiet", str(bare_repo)],
        check=True,
        capture_output=True,
    )
    seed = bare_repo.parent / "seed-worktree"
    subprocess.run(
        ["git", "clone", "--quiet", str(bare_repo), str(seed)],
        check=True,
        capture_output=True,
    )
    (seed / "README.md").write_text("keychecker e2e fixture\n")
    identity = ["-c", "user.email=e2e@example.invalid", "-c", "user.name=e2e"]
    subprocess.run(
        ["git", *identity, "add", "README.md"],
        cwd=seed,
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", *identity, "commit", "--quiet", "-m", "seed"],
        cwd=seed,
        check=True,
        capture_output=True,
    )
    branch = subprocess.run(
        ["git", "rev-parse", "--abbrev-ref", "HEAD"],
        cwd=seed,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    subprocess.run(
        ["git", "push", "--quiet", "origin", branch],
        cwd=seed,
        check=True,
        capture_output=True,
    )
    shutil.rmtree(seed)
    return bare_repo


def _generate_keypair(path: Path, comment: str) -> None:
    """Generate an ed25519 OpenSSH keypair at ``path`` (+ ``.pub``)."""
    subprocess.run(
        [
            "ssh-keygen",
            "-q",
            "-t",
            "ed25519",
            "-N",
            "",
            "-f",
            str(path),
            "-C",
            comment,
        ],
        check=True,
        capture_output=True,
    )
    os.chmod(path, 0o600)


class LoopbackSSHD:
    """A real sshd bound to 127.0.0.1 on an ephemeral port, non-root.

    Use :meth:`start` to build and launch; ``stop`` in teardown. The
    instance exposes the coordinates providers need: ``port``,
    ``username`` (the current OS user, which owns ``authorized_keys``),
    ``key_path`` (an authorized client key) and ``wrong_key_path`` (a
    keypair sshd will reject — for the denial path).
    """

    _READY_TIMEOUT_SECONDS = 10.0

    def __init__(
        self,
        root: Path,
        port: int,
        username: str,
        process: "subprocess.Popen[bytes]",
    ):
        self.root = root
        self.port = port
        self.username = username
        self._process = process
        self.key_path = root / "client_key"
        self.wrong_key_path = root / "wrong_key"
        self.log_path = root / "sshd.log"

    @classmethod
    def start(cls, root: Path, force_command_script: str) -> "LoopbackSSHD":
        """Write config/keys under ``root`` and launch sshd (non-root).

        ``force_command_script`` is the shell script every authenticated
        session runs (see :func:`banner_script` /
        :func:`git_service_script`). Raises ``RuntimeError`` with the
        sshd log when the server does not come up.
        """
        sshd = find_sshd()
        if not sshd:
            raise RuntimeError(
                "no sshd binary found; guard callers with sshd_skip_reason()"
            )
        root.mkdir(parents=True, exist_ok=True)

        _generate_keypair(root / "host_key", "keychecker-e2e-hostkey")
        _generate_keypair(root / "client_key", "keychecker-e2e-client")
        _generate_keypair(root / "wrong_key", "keychecker-e2e-unauthorized")
        authorized_keys = root / "authorized_keys"
        authorized_keys.write_bytes((root / "client_key.pub").read_bytes())

        script = root / "force_command.sh"
        script.write_text(force_command_script)
        script.chmod(0o755)

        port = cls._pick_port()
        config = root / "sshd_config"
        config.write_text(
            "\n".join(
                [
                    f"Port {port}",
                    "ListenAddress 127.0.0.1",
                    f"HostKey {root / 'host_key'}",
                    f"PidFile {root / 'sshd.pid'}",
                    f"AuthorizedKeysFile {authorized_keys}",
                    "PubkeyAuthentication yes",
                    "PasswordAuthentication no",
                    "KbdInteractiveAuthentication no",
                    "UsePAM no",
                    # Keys/config live under tmp_path_factory dirs whose
                    # permissions sshd's paranoia would reject.
                    "StrictModes no",
                    "X11Forwarding no",
                    "AllowTcpForwarding no",
                    "DisableForwarding yes",
                    f"ForceCommand {script}",
                    "",
                ]
            )
        )
        os.chmod(config, 0o600)

        check = subprocess.run(
            [sshd, "-t", "-f", str(config)], capture_output=True, text=True
        )
        if check.returncode != 0:
            detail = check.stderr.strip() or check.stdout.strip()
            raise RuntimeError(f"sshd rejected the e2e config: {detail}")

        log_path = root / "sshd.log"
        process = subprocess.Popen(
            [sshd, "-D", "-e", "-f", str(config), "-E", str(log_path)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        instance = cls(root, port, getpass.getuser(), process)
        try:
            instance._wait_ready()
        except Exception:
            instance.stop()
            raise
        return instance

    @staticmethod
    def _pick_port() -> int:
        return _free_port()

    def _wait_ready(self) -> None:
        """Poll until sshd accepts TCP connections, else surface the log."""
        deadline = time.monotonic() + self._READY_TIMEOUT_SECONDS
        while time.monotonic() < deadline:
            if self._process.poll() is not None:
                break  # exited early — report the log below
            try:
                with socket.create_connection(("127.0.0.1", self.port), timeout=0.5):
                    return
            except OSError:
                time.sleep(0.1)
        tail = ""
        if self.log_path.exists():
            tail = self.log_path.read_text(errors="ignore")[-2000:]
        raise RuntimeError(
            f"loopback sshd did not become ready on port {self.port} "
            f"(exit code {self._process.poll()}), log tail:\n{tail}"
        )

    def stop(self) -> None:
        """Terminate sshd; safe to call more than once."""
        if self._process.poll() is None:
            self._process.terminate()
            try:
                self._process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self._process.kill()
                self._process.wait(timeout=5)
