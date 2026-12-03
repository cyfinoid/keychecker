"""
Framagit-specific provider plugin for KeyChecker.

Framagit is a GitLab-based software forge hosted by Framasoft.
SSH host: framagit.org (user: git)
"""

from typing import Dict, Any, List, Optional
import re

from .base import BaseGitProvider, ServerConfig, build_repo_url


class FramagitProvider(BaseGitProvider):
    """Framagit provider implementation."""

    def __init__(
        self, timeout: int = 5, concurrency: int = 10, show_progress: bool = True
    ):
        """Initialize Framagit provider."""
        config = ServerConfig(
            name="framagit", hostname="framagit.org", port=22, username="git"
        )
        super().__init__(config, timeout, concurrency, show_progress)

    def _match_success(
        self, output: str, output_lower: str
    ) -> Optional[Dict[str, Any]]:
        """Framagit is GitLab-based: "Welcome to GitLab, @<username>!"."""
        if (
            "welcome to gitlab" in output_lower
            or "successfully authenticated" in output_lower
        ):
            match = re.search(r"Welcome to GitLab, @?(\w+)", output, re.IGNORECASE)
            if match:
                return {"authenticated": True, "username": match.group(1)}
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
        Discover Framagit organizations/groups.

        TODO: Implement Framagit organization discovery.
        """
        return []

    async def test_repository_access(
        self, private_key_path: str, owner: str, repo_name: str
    ) -> bool:
        """
        Test Framagit repository access.
        """
        repo_url = build_repo_url(self.config, owner, repo_name)
        return await self._run_git_ls_remote(private_key_path, repo_url)
