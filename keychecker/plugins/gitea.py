"""
Gitea-specific provider plugin for KeyChecker.
"""

import re
from typing import Dict, Any, List, Optional

from .base import (
    BaseGitProvider,
    ServerConfig,
    build_repo_url,
    custom_server_display_name,
)


class GiteaProvider(BaseGitProvider):
    """Gitea provider implementation."""

    def __init__(
        self, timeout: int = 5, concurrency: int = 10, show_progress: bool = True
    ):
        """Initialize Gitea provider."""
        config = ServerConfig(
            name="gitea", hostname="gitea.com", port=22, username="git"
        )
        super().__init__(config, timeout, concurrency, show_progress)

    async def validate_key(self, private_key_path: str) -> Dict[str, Any]:
        """
        Validate SSH key against Gitea and extract user information.

        Gitea returns specific banner format with username.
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

        # Check for Gitea success patterns
        if "hi there," in output_lower and "successfully authenticated" in output_lower:
            result["authenticated"] = True
            # Extract username from "Hi there, username!"
            match = re.search(r"Hi there, (.+)!", output, re.IGNORECASE)
            if match:
                result["username"] = match.group(1)
        elif "successfully authenticated" in output_lower:
            result["authenticated"] = True
            # Try other patterns if the standard one doesn't work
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
        Identify the Gitea username associated with the private key.
        """
        validation_result = await self.validate_key(private_key_path)
        return validation_result.get("username")

    async def discover_organizations(
        self, private_key_path: str, username: str
    ) -> List[str]:
        """
        Discover Gitea organizations.

        TODO: Implement Gitea organization discovery.
        """
        # Placeholder - return empty list for now
        return []

    async def test_repository_access(
        self, private_key_path: str, owner: str, repo_name: str
    ) -> bool:
        """
        Test Gitea repository access.
        """
        repo_url = f"git@gitea.com:{owner}/{repo_name}.git"
        return await self._run_git_ls_remote(private_key_path, repo_url)


class GiteaSelfHostedProvider(BaseGitProvider):
    """Self-hosted Gitea (and Gitea fork) provider implementation."""

    def __init__(
        self,
        hostname: str,
        port: int = 22,
        username: str = "git",
        timeout: int = 5,
        concurrency: int = 10,
        show_progress: bool = True,
    ):
        """Initialize self-hosted Gitea provider."""
        config = ServerConfig(
            name=custom_server_display_name("gitea", hostname, port),
            hostname=hostname,
            port=port,
            username=username,
        )
        super().__init__(config, timeout, concurrency, show_progress)

    async def validate_key(self, private_key_path: str) -> Dict[str, Any]:
        """
        Validate SSH key against self-hosted Gitea.

        Self-hosted Gitea instances print the same greeting as Gitea.com
        ("Hi there, <username>! You've successfully authenticated...").
        """
        exit_code, stdout, stderr = await self._run_ssh_command(private_key_path)

        # Combine stdout and stderr for analysis
        output = (stdout + stderr).strip()
        output_lower = output.lower()

        result: Dict[str, Any] = {
            "reachable": True,
            "authenticated": False,
            "username": None,
            "banner": output,
            "error": None,
        }

        # Connection failures first, then denials, so a customized banner
        # mentioning gitea is not misread as a success signal.
        if any(
            pattern in output_lower
            for pattern in [
                "connection refused",
                "connection timed out",
                "network is unreachable",
                "could not resolve hostname",
            ]
        ):
            result["reachable"] = False
            result["error"] = (
                f"Connection failed - {output.split()[0] if output else 'unknown'}"
            )
        elif any(
            pattern in output_lower
            for pattern in [
                "permission denied",
                "authentication failed",
                "publickey authentication failed",
                "access denied",
            ]
        ):
            result["authenticated"] = False
            result["error"] = "Authentication failed - key not authorized"
        elif (
            "hi there," in output_lower and "successfully authenticated" in output_lower
        ):
            result["authenticated"] = True
            match = re.search(r"Hi there, (.+)!", output, re.IGNORECASE)
            if match:
                result["username"] = match.group(1)
        elif "successfully authenticated" in output_lower or "hi there" in output_lower:
            result["authenticated"] = True
            # Try other patterns if the standard one doesn't work
            result["username"] = self._extract_username_from_banner(output)
        else:
            result["authenticated"] = False
            result["error"] = "Authentication failed - unrecognized server response"

        return result

    async def identify_user(self, private_key_path: str) -> Optional[str]:
        """Identify the Gitea username associated with the private key."""
        validation_result = await self.validate_key(private_key_path)
        return validation_result.get("username")

    async def discover_organizations(
        self, private_key_path: str, username: str
    ) -> List[str]:
        """No API discovery for self-hosted Gitea; manual orgs only."""
        return []

    async def test_repository_access(
        self, private_key_path: str, owner: str, repo_name: str
    ) -> bool:
        """Test self-hosted Gitea repository access."""
        repo_url = build_repo_url(self.config, owner, repo_name)
        return await self._run_git_ls_remote(private_key_path, repo_url)
