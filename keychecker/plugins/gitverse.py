"""
GitVerse-specific provider plugin for KeyChecker.

GitVerse is a Russian Git hosting platform by SberTech.
SSH host: gitverse.ru (user: git)
"""

from typing import List

from .base import BaseGitProvider, ServerConfig, build_repo_url


class GitVerseProvider(BaseGitProvider):
    """GitVerse provider implementation."""

    def __init__(
        self, timeout: int = 5, concurrency: int = 10, show_progress: bool = True
    ):
        """Initialize GitVerse provider."""
        config = ServerConfig(
            name="gitverse", hostname="gitverse.ru", port=22, username="git"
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
        Discover GitVerse organizations.

        TODO: Implement GitVerse organization discovery.
        """
        return []

    async def test_repository_access(
        self, private_key_path: str, owner: str, repo_name: str
    ) -> bool:
        """
        Test GitVerse repository access.
        """
        repo_url = build_repo_url(self.config, owner, repo_name)
        return await self._run_git_ls_remote(private_key_path, repo_url)
