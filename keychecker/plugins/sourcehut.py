"""
SourceHut (sr.ht)-specific provider plugin for KeyChecker.

SourceHut is a minimalist open source forge with Git and Mercurial hosting.
SSH host: git.sr.ht (user: git)
"""

from typing import Dict, Any, List, Optional
import re

from .base import BaseGitProvider, ServerConfig, build_repo_url


class SourceHutProvider(BaseGitProvider):
    """SourceHut provider implementation."""

    def __init__(
        self, timeout: int = 5, concurrency: int = 10, show_progress: bool = True
    ):
        """Initialize SourceHut provider."""
        config = ServerConfig(
            name="sourcehut", hostname="git.sr.ht", port=22, username="git"
        )
        super().__init__(config, timeout, concurrency, show_progress)

    def _match_success(
        self, output: str, output_lower: str
    ) -> Optional[Dict[str, Any]]:
        """SourceHut greets with "Welcome to sourcehut, <username>!"."""
        if "welcome to sourcehut" in output_lower:
            match = re.search(r"Welcome to sourcehut, (.+)!", output, re.IGNORECASE)
            if match:
                return {"authenticated": True, "username": match.group(1).strip()}
            return {"authenticated": True}
        if "successfully authenticated" in output_lower:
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
        Discover SourceHut organizations/namespaces.

        TODO: Implement SourceHut organization discovery.
        """
        return []

    async def test_repository_access(
        self, private_key_path: str, owner: str, repo_name: str
    ) -> bool:
        """
        Test SourceHut repository access.
        SourceHut uses ~owner/repo format.
        """
        repo_url = build_repo_url(
            self.config, owner, repo_name, path_template="~{owner}/{repo}"
        )
        return await self._run_git_ls_remote(private_key_path, repo_url)
