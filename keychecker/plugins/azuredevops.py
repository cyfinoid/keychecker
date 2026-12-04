"""
Azure DevOps-specific provider plugin for KeyChecker.

Azure DevOps is Microsoft's DevOps platform with Git repository hosting.
SSH host: ssh.dev.azure.com (user: git)
"""

from .base import (
    BaseGitProvider,
    ServerConfig,
    build_repo_url,
    custom_server_display_name,
)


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

    # TODO-stub removed: capability metadata (PLAN 5.1) replaces
    # silent empty org discovery. Base default returns [].
    ORG_DISCOVERY_CAPABILITY = "none"

    # Banner fragment for successful authentication (shared validate_key
    # decision tree; username extracted from the banner when present).
    _SUCCESS_PATTERNS = ["successfully authenticated"]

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

        The host comes from ``self.config`` so the self-hosted subclass
        (Azure DevOps Server, PLAN 6.6) inherits the same URL shape.
        """
        repo_url = build_repo_url(
            self.config, owner, repo_name, path_template="v3/{owner}/{repo}"
        )
        return await self._run_git_ls_remote(private_key_path, repo_url)


class AzureDevOpsSelfHostedProvider(AzureDevOpsProvider):
    """Self-hosted Azure DevOps Server provider (PLAN 6.6).

    Server banners match the cloud service, so validation is inherited
    unchanged; only the host configuration differs (``--server
    azuredevops@tfs.internal.corp``). Repository URLs keep the
    ``v3/{org}/{project}/{repo}`` shape against the instance host.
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
        """Initialize self-hosted Azure DevOps Server provider."""
        config = ServerConfig(
            name=custom_server_display_name("azuredevops", hostname, port),
            hostname=hostname,
            port=port,
            username=username,
        )
        # Explicit base init: skips the SaaS fixed-host __init__ (same
        # pattern as GitHubEnterpriseProvider).
        BaseGitProvider.__init__(self, config, timeout, concurrency, show_progress)
