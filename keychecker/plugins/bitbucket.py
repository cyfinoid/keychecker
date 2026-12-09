"""
Bitbucket-specific provider plugin for KeyChecker.

TODO: Implement Bitbucket-specific functionality.
"""

from typing import Dict, Any, Optional

from .base import (
    BaseGitProvider,
    ServerConfig,
    build_repo_url,
    custom_server_display_name,
)


class BitbucketProvider(BaseGitProvider):
    """Bitbucket provider implementation."""

    def __init__(
        self, timeout: int = 5, concurrency: int = 10, show_progress: bool = True
    ):
        """Initialize Bitbucket provider."""
        config = ServerConfig(
            name="bitbucket", hostname="bitbucket.org", port=22, username="git"
        )
        super().__init__(config, timeout, concurrency, show_progress)

    # TODO-stub removed: capability metadata (PLAN 5.1) replaces
    # silent empty org discovery. Base default returns [].
    ORG_DISCOVERY_CAPABILITY = "none"

    def _match_success(
        self, output: str, output_lower: str
    ) -> Optional[Dict[str, Any]]:
        """Bitbucket confirms the key; it never reveals usernames."""
        if "authenticated via ssh key" in output_lower:
            return {"authenticated": True}
        return None

    async def test_repository_access(
        self, private_key_path: str, owner: str, repo_name: str
    ) -> bool:
        """
        Test Bitbucket repository access.

        TODO: Implement Bitbucket-specific repository testing.
        """
        repo_url = build_repo_url(self.config, owner, repo_name)
        return await self._run_git_ls_remote(private_key_path, repo_url)


class BitbucketSelfHostedProvider(BitbucketProvider):
    """Self-hosted Bitbucket Data Center provider (PLAN 6.6).

    Data Center instances use the same SSH banner as the cloud service
    ("authenticated via ssh key"), so validation is inherited unchanged;
    only the host configuration differs (``--server
    bitbucket@git.internal.corp:7999``).
    """

    def __init__(
        self,
        hostname: str,
        port: int = 22,
        username: str = "git",
        timeout: int = 5,
        concurrency: int = 10,
        show_progress: bool = True,
    ):
        """Initialize self-hosted Bitbucket provider."""
        config = ServerConfig(
            name=custom_server_display_name("bitbucket", hostname, port),
            hostname=hostname,
            port=port,
            username=username,
        )
        # Explicit base init: skips the SaaS fixed-host __init__ (same
        # pattern as GitHubEnterpriseProvider).
        BaseGitProvider.__init__(self, config, timeout, concurrency, show_progress)
