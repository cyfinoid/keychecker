"""
Launchpad-specific provider plugin for KeyChecker.

Launchpad is Canonical/Ubuntu's platform for code hosting, now supporting Git.
SSH host: git.launchpad.net (user: git)
"""

from typing import List

from .base import BaseGitProvider, ServerConfig, build_repo_url


class LaunchpadProvider(BaseGitProvider):
    """Launchpad provider implementation."""

    def __init__(
        self, timeout: int = 5, concurrency: int = 10, show_progress: bool = True
    ):
        """Initialize Launchpad provider."""
        config = ServerConfig(
            name="launchpad", hostname="git.launchpad.net", port=22, username="git"
        )
        super().__init__(config, timeout, concurrency, show_progress)

    # Banner fragment for successful authentication (shared
    # validate_key decision tree; username extracted from the banner
    # when the server includes one).
    _SUCCESS_PATTERNS = ["successfully authenticated"]

    async def discover_organizations(
        self, private_key_path: str, username: str
    ) -> List[str]:
        """
        Discover Launchpad organizations/teams.

        TODO: Implement Launchpad organization/team discovery.
        """
        return []

    async def test_repository_access(
        self, private_key_path: str, owner: str, repo_name: str
    ) -> bool:
        """
        Test Launchpad repository access.
        """
        repo_url = build_repo_url(
            self.config, owner, repo_name, path_template="{owner}/{repo}"
        )
        return await self._run_git_ls_remote(private_key_path, repo_url)
