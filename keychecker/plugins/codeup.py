"""
CodeUP (Alibaba Cloud)-specific provider plugin for KeyChecker.

CodeUP is Alibaba Cloud's DevOps Git hosting platform (part of Yunxiao).
SSH host: codeup.aliyun.com (user: git)
Banner: "Welcome to Codeup, <username>!"
"""

from typing import Dict, Any, List, Optional
import re

from .base import BaseGitProvider, ServerConfig, build_repo_url


class CodeupProvider(BaseGitProvider):
    """CodeUP provider implementation."""

    def __init__(
        self, timeout: int = 5, concurrency: int = 10, show_progress: bool = True
    ):
        """Initialize CodeUP provider."""
        config = ServerConfig(
            name="codeup", hostname="codeup.aliyun.com", port=22, username="git"
        )
        super().__init__(config, timeout, concurrency, show_progress)

    def _match_success(
        self, output: str, output_lower: str
    ) -> Optional[Dict[str, Any]]:
        """CodeUP greets with "Welcome to Codeup, <username>!"."""
        if "welcome to codeup" in output_lower:
            match = re.search(r"Welcome to Codeup, (.+?)(?:!|$)", output, re.IGNORECASE)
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
        Discover CodeUP organizations.

        TODO: Implement CodeUP organization discovery.
        """
        return []

    async def test_repository_access(
        self, private_key_path: str, owner: str, repo_name: str
    ) -> bool:
        """
        Test CodeUP repository access.
        """
        repo_url = build_repo_url(self.config, owner, repo_name)
        return await self._run_git_ls_remote(private_key_path, repo_url)
