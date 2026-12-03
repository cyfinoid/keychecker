"""
Azure DevOps-specific provider plugin for KeyChecker.

Azure DevOps is Microsoft's DevOps platform with Git repository hosting.
SSH host: ssh.dev.azure.com (user: git)
"""

from typing import Dict, Any, List, Optional

from .base import BaseGitProvider, ServerConfig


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

    async def validate_key(self, private_key_path: str) -> Dict[str, Any]:
        """
        Validate SSH key against Azure DevOps and extract user information.

        Azure DevOps returns specific banner with authentication status.
        """
        exit_code, stdout, stderr = await self._run_ssh_command(private_key_path)

        # Combine stdout and stderr for analysis
        output = (stdout + stderr).strip()
        output_lower = output.lower()

        result = {
            "reachable": True,
            "authenticated": False,
            "username": None,
            "banner": output,
            "error": None,
        }

        # Check for Azure DevOps success patterns
        if "successfully authenticated" in output_lower:
            result["authenticated"] = True
            username = self._extract_username_from_banner(output)
            if username:
                result["username"] = username
        elif any(
            pattern in output_lower
            for pattern in [
                "permission denied (publickey)",
                "permission denied for user",
                "authentication failed",
                "publickey authentication failed",
            ]
        ):
            result["authenticated"] = False
            result["error"] = "Authentication failed - key not authorized"
        elif any(
            pattern in output_lower
            for pattern in [
                "connection refused",
                "connection timed out",
                "network is unreachable",
            ]
        ):
            result["reachable"] = False
            result["error"] = (
                f"Connection failed - {output.split()[0] if output else 'unknown'}"
            )
        elif exit_code != 0:
            result["authenticated"] = False
            result["error"] = "Authentication failed - unknown error"

        return result

    async def identify_user(self, private_key_path: str) -> Optional[str]:
        """
        Identify the Azure DevOps username associated with the private key.
        """
        validation_result = await self.validate_key(private_key_path)
        return validation_result.get("username")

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
        repo_url = f"git@ssh.dev.azure.com:v3/{owner}/{repo_name}"
        return await self._run_git_ls_remote(private_key_path, repo_url)
