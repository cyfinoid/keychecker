"""
Opt-in smoke tests against real hosting providers.

The default suite is 100% hermetic (CONTRIBUTING.md) — nothing here
runs unless explicitly requested, in two layers of gating:

1. pytest marker: deselected by default (``-m "not live"`` in
   ``[tool.pytest.ini_options].addopts``); run with ``pytest -m live``.
2. Environment + connectivity: requires ``KEYCHECKER_LIVE_TESTS=1``
   and a reachable provider SSH endpoint, so even a forced ``-m live``
   run on an air-gapped machine skips instead of failing.

Run explicitly::

    KEYCHECKER_LIVE_TESTS=1 uv run pytest -m live -v

Optional positive path: export ``KEYCHECKER_LIVE_SSH_KEY`` pointing at
a private key that IS authorized on the GitHub account to also verify
username extraction against the live banner.

These tests assert only classification of an UNAUTHORIZED key (the
stable, rate-limit-friendly case): that github.com/gitlab.com answer
with the standard "Permission denied (publickey)" banner through the
real network path, which guards against real-world banner/regression
drift the fakes cannot see.
"""

import os
import socket

import pytest

from keychecker.plugins.github import GitHubProvider
from keychecker.plugins.gitlab import GitLabProvider

pytestmark = [pytest.mark.live]

_LIVE_GATE_ENV = "KEYCHECKER_LIVE_TESTS"
_LIVE_KEY_ENV = "KEYCHECKER_LIVE_SSH_KEY"


def _tcp_reachable(host: str, port: int = 22, timeout: float = 5.0) -> bool:
    """True when a TCP connection to host:port succeeds."""
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def _live_skip_reason() -> str:
    if not os.environ.get(_LIVE_GATE_ENV):
        return f"set {_LIVE_GATE_ENV}=1 to run live smoke tests"
    if not _tcp_reachable("github.com"):
        return "github.com:22 unreachable from this machine"
    if not _tcp_reachable("gitlab.com"):
        return "gitlab.com:22 unreachable from this machine"
    return ""


_skip_reason = _live_skip_reason()
if _skip_reason:
    pytestmark.append(pytest.mark.skip(reason=_skip_reason))


class TestLiveProviderBanners:
    @pytest.mark.parametrize(
        "provider_name, provider_cls",
        [
            ("github.com", GitHubProvider),
            ("gitlab.com", GitLabProvider),
        ],
    )
    async def test_unauthorized_key_is_classified_as_denied(
        self, provider_name, provider_cls, ed25519_key_file
    ):
        provider = provider_cls(show_progress=False)
        result = await provider.validate_key(ed25519_key_file)

        assert result["reachable"] is True, result["banner"]
        assert result["authenticated"] is False
        assert result["username"] is None
        assert result["error"] == "Authentication failed - key not authorized"
        assert "permission denied" in result["banner"].lower()

    @pytest.mark.skipif(
        not os.environ.get(_LIVE_KEY_ENV),
        reason=f"point {_LIVE_KEY_ENV} at a key authorized on the account",
    )
    async def test_authorized_key_extracts_username(self):
        key_path = os.environ[_LIVE_KEY_ENV]
        provider = GitHubProvider(show_progress=False)
        result = await provider.validate_key(key_path)

        assert result["authenticated"] is True, result["banner"]
        assert result["username"], result["banner"]
