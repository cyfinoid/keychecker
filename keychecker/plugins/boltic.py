"""
Boltic (Fynd Boltic)-specific provider plugin for KeyChecker.

Fynd Boltic is a serverless platform with Git integration.
SSH host: ssh.git.boltic.io (user: git)
"""

from typing import List

from .base import BaseGitProvider, ServerConfig, build_repo_url


class BolticProvider(BaseGitProvider):
    """Boltic provider implementation."""

    def __init__(
        self, timeout: int = 5, concurrency: int = 10, show_progress: bool = True
    ):
        """Initialize Boltic provider."""
        config = ServerConfig(
            name="boltic", hostname="ssh.git.boltic.io", port=22, username="git"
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
        Discover Boltic organizations.

        TODO: Implement Boltic organization discovery.
        """
        return []

    async def test_repository_access(
        self, private_key_path: str, owner: str, repo_name: str
    ) -> bool:
        """
        Test Boltic repository access.
        """
        repo_url = build_repo_url(self.config, owner, repo_name)
        return await self._run_git_ls_remote(private_key_path, repo_url)
