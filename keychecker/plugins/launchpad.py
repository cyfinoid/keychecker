"""
Launchpad-specific provider plugin for KeyChecker.

Launchpad is Canonical/Ubuntu's platform for code hosting, now supporting Git.
SSH host: git.launchpad.net (user: git)
"""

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
        Test Launchpad repository access.
        """
        repo_url = build_repo_url(
            self.config, owner, repo_name, path_template="{owner}/{repo}"
        )
        return await self._run_git_ls_remote(private_key_path, repo_url)
