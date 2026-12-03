"""
Codeberg-specific provider plugin for KeyChecker.

TODO: Implement Codeberg-specific functionality.
"""

import re
from typing import Dict, Any, List, Optional

from .base import BaseGitProvider, ServerConfig, build_repo_url


class CodebergProvider(BaseGitProvider):
    """Codeberg provider implementation."""

    def __init__(
        self, timeout: int = 5, concurrency: int = 10, show_progress: bool = True
    ):
        """Initialize Codeberg provider."""
        config = ServerConfig(
            name="codeberg", hostname="codeberg.org", port=22, username="git"
        )
        super().__init__(config, timeout, concurrency, show_progress)

    def _match_success(
        self, output: str, output_lower: str
    ) -> Optional[Dict[str, Any]]:
        """Codeberg greets with "Hi there, <username>!" (fallback: auth-success)."""
        if "hi there," in output_lower and "successfully authenticated" in output_lower:
            match = re.search(r"Hi there, (.+)!", output, re.IGNORECASE)
            if match:
                return {"authenticated": True, "username": match.group(1)}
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
        Discover Codeberg organizations.

        TODO: Implement Codeberg organization discovery.
        """
        # Placeholder - return empty list for now
        return []

    async def test_repository_access(
        self, private_key_path: str, owner: str, repo_name: str
    ) -> bool:
        """
        Test Codeberg repository access.

        TODO: Implement Codeberg-specific repository testing.
        """
        repo_url = build_repo_url(self.config, owner, repo_name)
        return await self._run_git_ls_remote(private_key_path, repo_url)
