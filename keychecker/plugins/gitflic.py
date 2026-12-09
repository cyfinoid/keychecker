"""
GitFlic-specific provider plugin for KeyChecker.

GitFlic is a Russian Git hosting and DevSecOps platform.
SSH host: gitflic.ru (user: git)
"""

from .base import BaseGitProvider, ServerConfig, build_repo_url


class GitFlicProvider(BaseGitProvider):
    """GitFlic provider implementation."""

    def __init__(
        self, timeout: int = 5, concurrency: int = 10, show_progress: bool = True
    ):
        """Initialize GitFlic provider."""
        config = ServerConfig(
            name="gitflic", hostname="gitflic.ru", port=22, username="git"
        )
        super().__init__(config, timeout, concurrency, show_progress)

    # TODO-stub removed: capability metadata (PLAN 5.1) replaces
    # silent empty org discovery. Base default returns [].
    ORG_DISCOVERY_CAPABILITY = "none"

    # Banner fragment for successful authentication (shared
    # validate_key decision tree; username extracted from the banner
    # when the server includes one).
    _SUCCESS_PATTERNS = ["successfully authenticated"]

    async def test_repository_access(
        self, private_key_path: str, owner: str, repo_name: str
    ) -> bool:
        """
        Test GitFlic repository access.
        """
        repo_url = build_repo_url(self.config, owner, repo_name)
        return await self._run_git_ls_remote(private_key_path, repo_url)
