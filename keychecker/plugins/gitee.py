"""
Gitee (码云)-specific provider plugin for KeyChecker.

Gitee is China's largest Git hosting platform, operated by OSCHINA.
SSH host: gitee.com (user: git)
"""

from typing import Dict, Any, List, Optional
import re

from .base import BaseGitProvider, ServerConfig, build_repo_url


class GiteeProvider(BaseGitProvider):
    """Gitee provider implementation."""

    def __init__(
        self, timeout: int = 5, concurrency: int = 10, show_progress: bool = True
    ):
        """Initialize Gitee provider."""
        config = ServerConfig(
            name="gitee", hostname="gitee.com", port=22, username="git"
        )
        super().__init__(config, timeout, concurrency, show_progress)

    def _match_success(
        self, output: str, output_lower: str
    ) -> Optional[Dict[str, Any]]:
        """Gitee greets with "Hi <username>!" after successful auth."""
        if "successfully authenticated" in output_lower:
            match = re.search(r"Hi (.+)!", output, re.IGNORECASE)
            if match:
                return {"authenticated": True, "username": match.group(1).strip()}
            # No "Hi <name>!" greeting — fall back to the shared banner
            # heuristics (pre-refactor behavior; caught by the Phase 4
            # fresh-eyes A/B probe).
            update: Dict[str, Any] = {"authenticated": True}
            username = self._extract_username_from_banner(output)
            if username:
                update["username"] = username
            return update
        return None

    async def discover_organizations(
        self, private_key_path: str, username: str
    ) -> List[str]:
        """
        Discover Gitee organizations.

        TODO: Implement Gitee organization discovery.
        """
        return []

    async def test_repository_access(
        self, private_key_path: str, owner: str, repo_name: str
    ) -> bool:
        """
        Test Gitee repository access.
        """
        repo_url = build_repo_url(self.config, owner, repo_name)
        return await self._run_git_ls_remote(private_key_path, repo_url)
