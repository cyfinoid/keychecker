"""
Assembla-specific provider plugin for KeyChecker.

Assembla is a source code hosting and collaboration platform.
SSH host: git.assembla.com (user: Git)
"""

from typing import List

from .base import BaseGitProvider, ServerConfig, build_repo_url


class AssemblaProvider(BaseGitProvider):
    """Assembla provider implementation."""

    def __init__(
        self, timeout: int = 5, concurrency: int = 10, show_progress: bool = True
    ):
        """Initialize Assembla provider."""
        config = ServerConfig(
            name="assembla", hostname="git.assembla.com", port=22, username="Git"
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
        Discover Assembla organizations.

        TODO: Implement Assembla organization discovery.
        """
        return []

    async def test_repository_access(
        self, private_key_path: str, owner: str, repo_name: str
    ) -> bool:
        """
        Test Assembla repository access.
        """
        repo_url = build_repo_url(self.config, owner, repo_name, login_user="git")
        return await self._run_git_ls_remote(private_key_path, repo_url)
