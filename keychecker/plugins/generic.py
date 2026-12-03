"""
Generic SSH server provider for custom / self-hosted Git targets.

Used when a custom server target (``--server`` / ``--servers-file``) has
no explicit software type. Authentication is decided from the SSH exit
path and banner text without assuming a specific product; username
extraction falls back to the common banner patterns shared by all
providers.
"""

from typing import Dict, Any, List, Optional

from .base import (
    BaseGitProvider,
    ServerConfig,
    build_repo_url,
    custom_server_display_name,
)

# Banner fragments that indicate the SSH transport itself failed — the
# server was not reachable, so no authentication verdict is possible.
_UNREACHABLE_PATTERNS = [
    "connection refused",
    "connection timed out",
    "network is unreachable",
    "could not resolve hostname",
]

# Banner fragments that indicate the transport worked but the key was
# rejected.
_DENIED_PATTERNS = [
    "permission denied",
    "authentication failed",
    "access denied",
]

# Banner fragments accepted as successful authentication when the exit
# code is non-zero (several git servers exit 1 after printing a greeting).
_SUCCESS_PATTERNS = [
    "successfully authenticated",
    "welcome",
]


class GenericSSHProvider(BaseGitProvider):
    """Type-agnostic provider for custom SSH servers."""

    def __init__(
        self,
        hostname: str,
        port: int = 22,
        username: str = "git",
        timeout: int = 5,
        concurrency: int = 10,
        show_progress: bool = True,
    ):
        """Initialize a generic provider for a custom host."""
        config = ServerConfig(
            name=custom_server_display_name("generic", hostname, port),
            hostname=hostname,
            port=port,
            username=username,
        )
        super().__init__(config, timeout, concurrency, show_progress)

    async def validate_key(self, private_key_path: str) -> Dict[str, Any]:
        """Validate the key against the custom server via SSH."""
        exit_code, stdout, stderr = await self._run_ssh_command(private_key_path)

        # Combine stdout and stderr for analysis (git servers print the
        # greeting on stderr).
        output = (stdout + stderr).strip()
        output_lower = output.lower()

        result: Dict[str, Any] = {
            "reachable": True,
            "authenticated": False,
            "username": None,
            "banner": output,
            "error": None,
        }

        if any(pattern in output_lower for pattern in _UNREACHABLE_PATTERNS):
            result["reachable"] = False
            result["error"] = (
                f"Connection failed - {output.split()[0] if output else 'unknown'}"
            )
        elif any(pattern in output_lower for pattern in _DENIED_PATTERNS):
            result["error"] = "Authentication failed - key not authorized"
        elif exit_code == 0:
            # Clean exit: authenticated (many servers allow shell/pty and
            # exit 0 without a recognizable greeting).
            result["authenticated"] = True
            result["username"] = self._extract_username_from_banner(output)
        elif any(pattern in output_lower for pattern in _SUCCESS_PATTERNS):
            # Non-zero exit but a greeting that indicates authentication
            # succeeded (GitHub-style "Hi <user>! You've successfully
            # authenticated..." exits 1).
            result["authenticated"] = True
            result["username"] = self._extract_username_from_banner(output)
        else:
            result["error"] = "Authentication failed - unrecognized server response"

        return result

    async def identify_user(self, private_key_path: str) -> Optional[str]:
        """Identify the username associated with the key, if any."""
        validation_result = await self.validate_key(private_key_path)
        return validation_result.get("username")

    async def discover_organizations(
        self, private_key_path: str, username: str
    ) -> List[str]:
        """No API discovery for generic servers; manual orgs only."""
        return []

    async def test_repository_access(
        self, private_key_path: str, owner: str, repo_name: str
    ) -> bool:
        """Test repository access with git ls-remote against the custom host."""
        repo_url = build_repo_url(self.config, owner, repo_name)
        return await self._run_git_ls_remote(private_key_path, repo_url)
