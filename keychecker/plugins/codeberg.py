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
        self,
        timeout: int = 5,
        concurrency: int = 10,
        show_progress: bool = True,
        api_token: Optional[str] = None,
    ):
        """Initialize Codeberg provider."""
        config = ServerConfig(
            name="codeberg", hostname="codeberg.org", port=22, username="git"
        )
        # HTTPS base for anonymous public-repo probes (PLAN 6.2)
        config.https_base = "https://codeberg.org"
        super().__init__(config, timeout, concurrency, show_progress)
        self.api_token = api_token

    ORG_DISCOVERY_CAPABILITY = "token-required"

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
        Discover Codeberg organizations via the Forgejo v1 API (PLAN 5.2).

        Requires a token (``--codeberg-token`` / ``CODEBERG_TOKEN``): the
        endpoint returns 401 without credentials (verified 2026-12-03).
        """
        if not self.api_token:
            return []
        return await self._fetch_gitea_family_orgs(
            "https://codeberg.org", username, self.api_token
        )

    async def test_repository_access(
        self, private_key_path: str, owner: str, repo_name: str
    ) -> bool:
        """
        Test Codeberg repository access.

        TODO: Implement Codeberg-specific repository testing.
        """
        repo_url = build_repo_url(self.config, owner, repo_name)
        return await self._run_git_ls_remote(private_key_path, repo_url)
