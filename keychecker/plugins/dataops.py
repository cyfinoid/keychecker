"""
DataOps.live-specific provider plugin for KeyChecker.

DataOps.live is a data engineering platform with Git integration.
SSH host: app.dataops.live (user: git)
"""

from typing import List

from .base import BaseGitProvider, ServerConfig, build_repo_url


class DataOpsProvider(BaseGitProvider):
    """DataOps.live provider implementation."""

    def __init__(
        self, timeout: int = 5, concurrency: int = 10, show_progress: bool = True
    ):
        """Initialize DataOps provider."""
        config = ServerConfig(
            name="dataops", hostname="app.dataops.live", port=22, username="git"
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
        Discover DataOps organizations.

        TODO: Implement DataOps organization discovery.
        """
        return []

    async def test_repository_access(
        self, private_key_path: str, owner: str, repo_name: str
    ) -> bool:
        """
        Test DataOps repository access.
        """
        repo_url = build_repo_url(self.config, owner, repo_name)
        return await self._run_git_ls_remote(private_key_path, repo_url)
