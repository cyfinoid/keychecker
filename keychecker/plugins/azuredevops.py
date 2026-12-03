"""
Azure DevOps-specific provider plugin for KeyChecker.

Azure DevOps is Microsoft's DevOps platform with Git repository hosting.
SSH host: ssh.dev.azure.com (user: git)
"""

from typing import List

from .base import BaseGitProvider, ServerConfig, build_repo_url


class AzureDevOpsProvider(BaseGitProvider):
    """Azure DevOps provider implementation."""

    def __init__(
        self, timeout: int = 5, concurrency: int = 10, show_progress: bool = True
    ):
        """Initialize Azure DevOps provider."""
        config = ServerConfig(
            name="azuredevops", hostname="ssh.dev.azure.com", port=22, username="git"
        )
        super().__init__(config, timeout, concurrency, show_progress)

    # Banner fragment for successful authentication (shared validate_key
    # decision tree; username extracted from the banner when present).
    _SUCCESS_PATTERNS = ["successfully authenticated"]

    async def discover_organizations(
        self, private_key_path: str, username: str
    ) -> List[str]:
        """
        Discover Azure DevOps organizations.

        TODO: Implement Azure DevOps organization discovery (via REST API).
        """
        return []

    async def test_repository_access(
        self, private_key_path: str, owner: str, repo_name: str
    ) -> bool:
        """
        Test Azure DevOps repository access.

        Azure DevOps SSH URLs follow:
        ``git@ssh.dev.azure.com:v3/{org}/{project}/{repo}`` — three path
        segments (per Microsoft's SSH documentation; re-verify against the
        official docs when working on PLAN task 6.5/6.6). Discovery only
        supplies an owner and a repo name, so ``owner`` must be the
        compound ``organization/project`` to produce a valid 3-segment URL.
        """
        repo_url = build_repo_url(
            self.config, owner, repo_name, path_template="v3/{owner}/{repo}"
        )
        return await self._run_git_ls_remote(private_key_path, repo_url)
