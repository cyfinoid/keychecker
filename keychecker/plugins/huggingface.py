"""
Hugging Face-specific provider plugin for KeyChecker.
"""

import re
from typing import Dict, Any, List, Optional

from .base import BaseGitProvider, ServerConfig, build_repo_url


class HuggingFaceProvider(BaseGitProvider):
    """Hugging Face-specific provider implementation."""

    def __init__(
        self,
        timeout: int = 5,
        concurrency: int = 10,
        show_progress: bool = True,
    ):
        """Initialize Hugging Face provider."""
        config = ServerConfig(
            name="huggingface", hostname="hf.co", port=22, username="git"
        )
        # HTTPS base for anonymous public-repo probes (PLAN 6.2)
        config.https_base = "https://huggingface.co"
        super().__init__(config, timeout, concurrency, show_progress)

    ORG_DISCOVERY_CAPABILITY = "heuristic"

    def _match_success(
        self, output: str, output_lower: str
    ) -> Optional[Dict[str, Any]]:
        """Hugging Face greets with "Hi <username>, welcome to Hugging Face"."""
        if "hi " in output_lower and "welcome to hugging face" in output_lower:
            match = re.search(
                r"Hi (.+), welcome to Hugging Face", output, re.IGNORECASE
            )
            if not match:
                return {"authenticated": True}
            username = match.group(1)
            if username.lower() == "anonymous":
                # Anonymous access - not actually authenticated
                return {
                    "authenticated": False,
                    "error": "Anonymous access - key not authorized",
                }
            return {"authenticated": True, "username": username}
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
        Discover organizations for the user.

        Hugging Face has no public org-membership API, so this uses the
        shared heuristic probing (identical to the GitHub provider's).
        """
        return await self._discover_organizations_heuristic(private_key_path, username)

    async def test_repository_access(
        self, private_key_path: str, owner: str, repo_name: str
    ) -> bool:
        """
        Test if a repository is accessible with the given key.

        Args:
            private_key_path: Path to SSH private key
            owner: Repository owner (user or organization)
            repo_name: Repository name

        Returns:
            True if repository is accessible, False otherwise
        """
        repo_url = build_repo_url(self.config, owner, repo_name)
        return await self._run_git_ls_remote(private_key_path, repo_url)
