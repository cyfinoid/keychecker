"""
Git server validation functionality for GitHub, GitLab, Bitbucket, etc.
"""

import asyncio
from typing import Dict, Any, Optional, List, AsyncGenerator, cast

from ..plugins import (
    AzureDevOpsSelfHostedProvider,
    BitbucketSelfHostedProvider,
    GitHubEnterpriseProvider,
    GitLabSelfHostedProvider,
    GiteaSelfHostedProvider,
    GenericSSHProvider,
)
from ..plugins.base import custom_server_display_name
from ..plugins.registry import provider_classes


def detect_server_type(banner: str) -> str:
    """
    Classify a custom server's SSH banner into a custom TYPE (PLAN 6.4).

    Order matters: Gitea's greeting contains "Hi there," which would also
    match GitHub's generic "Hi <name>!" heuristic, so the more specific
    signatures are checked first. Unrecognized banners fall back to
    ``generic`` (works with any SSH git server).
    """
    b = (banner or "").lower()
    if "welcome to gitlab" in b:
        return "gitlab"
    if "hi there," in b:
        return "gitea"
    if "authenticated via ssh key" in b:
        return "bitbucket"
    if "hi " in b:
        return "github"
    return "generic"


# Provider classes usable for custom server targets (--server/--servers-file),
# keyed by the TYPE segment of the ``[TYPE@]HOST[:PORT]`` specification.
# Typed as ``Dict[str, type]`` because the concrete classes share only the
# abstract BaseGitProvider, which cannot be instantiated directly.
# bitbucket/azuredevops cover enterprise self-hosted deployments (Bitbucket
# Data Center, Azure DevOps Server) — their banner handling and SSH
# invocation are config-driven, so they work against any host (PLAN 6.6).
CUSTOM_PROVIDER_TYPES: Dict[str, type] = {
    "gitlab": GitLabSelfHostedProvider,
    "gitea": GiteaSelfHostedProvider,
    "github": GitHubEnterpriseProvider,
    "generic": GenericSSHProvider,
    "bitbucket": BitbucketSelfHostedProvider,
    "azuredevops": AzureDevOpsSelfHostedProvider,
}


class ServerValidator:
    """Validates SSH keys against Git hosting servers using plugins."""

    def __init__(
        self,
        timeout: int = 5,
        concurrency: int = 10,
        github_token: Optional[str] = None,
        show_progress: bool = True,
        gitea_token: Optional[str] = None,
        codeberg_token: Optional[str] = None,
        gitee_token: Optional[str] = None,
    ):
        self.timeout = timeout
        self.concurrency = concurrency

        # Built-in providers come from the plugin registry (single source of
        # truth, PLAN 4.1); every provider shares the same constructor
        # signature apart from the org-API tokens.
        self.providers = {
            name: cls(
                timeout=timeout, concurrency=concurrency, show_progress=show_progress
            )
            for name, cls in provider_classes().items()
        }
        # Org-API tokens (PLAN 5.2). GitHub: optional, improves api.github.com
        # rate limits. Gitea/Codeberg/Gitee: REQUIRED for their org endpoints
        # (401 without credentials — verified 2026-12-03).
        for provider_name, token in (
            ("github", github_token),
            ("gitea", gitea_token),
            ("codeberg", codeberg_token),
            ("gitee", gitee_token),
        ):
            if token and provider_name in self.providers:
                self.providers[provider_name].api_token = token

    def add_custom_servers(
        self,
        specs: List[Dict[str, Any]],
        ssh_user: str = "git",
        show_progress: bool = True,
        use_ssh_config: bool = False,
    ) -> List[str]:
        """Register custom server targets (issue #63).

        Each spec is a parsed ``[TYPE@]HOST[:PORT]`` target:
        ``{"type": str, "hostname": str, "port": int}``. Providers are
        instantiated with ``ssh_user`` as the SSH login user (for
        deployments that changed it from ``git``) and registered under a
        collision-safe display name (``TYPE-HOST[:PORT]``).

        Args:
            specs: Parsed custom server specifications
            ssh_user: SSH login username for all custom targets
            show_progress: Whether custom providers may show progress bars

        Returns:
            The registered display names, in spec order
        """
        names: List[str] = []
        for spec in specs:
            server_type = spec["type"]
            provider_cls = CUSTOM_PROVIDER_TYPES.get(server_type)
            if provider_cls is None:
                raise ValueError(
                    "unknown server type {!r}; choose from: {}".format(
                        server_type, ", ".join(sorted(CUSTOM_PROVIDER_TYPES))
                    )
                )
            name = custom_server_display_name(
                server_type, spec["hostname"], spec["port"]
            )
            self.providers[name] = provider_cls(
                hostname=spec["hostname"],
                port=spec["port"],
                username=ssh_user,
                timeout=self.timeout,
                concurrency=self.concurrency,
                show_progress=show_progress,
            )
            if use_ssh_config:
                self.providers[name].config.use_ssh_config = True
            names.append(name)
        # Dedupe display names: an explicit spec and an auto-detected spec
        # can resolve to the same display name (e.g. --server gitea@host
        # plus --server host that detects gitea) — the dict keeps one
        # provider, so the validated-names list must not duplicate it.
        return list(dict.fromkeys(names))

    async def validate_servers_streaming(
        self, private_key_path: str, server_names: List[str]
    ) -> AsyncGenerator[tuple[str, Dict[str, Any]], None]:
        """
        Validate SSH key against multiple servers using plugins concurrently,
        yielding results as they complete.

        Validations run in parallel, bounded by ``self.concurrency`` so a large
        provider list (e.g. ``--validate all``) does not open an unbounded number
        of SSH connections at once. Results are yielded in completion order — the
        caller collects them into a dict keyed by server name, so ordering does
        not matter. Progress bars are disabled by the CLI during validation, so
        concurrent execution does not interleave terminal output.

        Args:
            private_key_path: Path to SSH private key
            server_names: List of server names to validate against

        Yields:
            Tuple of (server_name, result) as each validation completes
        """
        semaphore = asyncio.Semaphore(max(1, self.concurrency))

        async def _validate_one(name: str) -> tuple[str, Dict[str, Any]]:
            provider = self.providers[name.lower()]
            async with semaphore:
                try:
                    result = await provider.validate_key(private_key_path)
                except Exception as e:
                    result = {
                        "reachable": False,
                        "error": str(e),
                        "username": None,
                        "authenticated": False,
                    }
            return name, result

        tasks = [
            asyncio.create_task(_validate_one(server_name))
            for server_name in server_names
            if server_name.lower() in self.providers
        ]

        for completed in asyncio.as_completed(tasks):
            server_name, result = await completed
            yield server_name, result

    async def check_github_signing_key(
        self, public_key: str, username: Optional[str] = None
    ) -> Optional[Dict[str, Any]]:
        """Check whether ``public_key`` is a GitHub commit-signing key.

        Delegates to the built-in ``github`` provider (public REST
        endpoint ``/users/{username}/ssh_signing_keys``). Returns ``None``
        when no GitHub provider with that capability is registered (for
        example test doubles or custom-only runs), so callers can tell
        "check unavailable" apart from "checked, no match".
        """
        provider = self.providers.get("github")
        checker = getattr(provider, "check_signing_key", None)
        if checker is None:
            return None
        return cast(Dict[str, Any], await checker(public_key, username))

    async def discover_organizations_only(
        self,
        private_key_path: str,
        server_name: str,
        manual_orgs: Optional[List[str]] = None,
        discover_via_api: bool = True,
    ) -> Dict[str, Any]:
        """
        Discover organizations for the key owner without testing repositories.

        Args:
            private_key_path: Path to SSH private key
            server_name: Name of the server to test against
            manual_orgs: Org names supplied by the user (merged with discovery)
            discover_via_api: When False, skip automatic org discovery

        Returns:
            Dictionary with organization discovery results
        """
        if server_name.lower() not in self.providers:
            raise ValueError(
                f"Unsupported server: {server_name}. "
                f"Supported: {list(self.providers.keys())}"
            )

        provider = self.providers[server_name.lower()]

        # Get organization discovery info from the provider
        return cast(
            Dict[str, Any],
            await provider.discover_organizations_only(
                private_key_path, manual_orgs, discover_via_api
            ),
        )

    async def discover_repositories(
        self,
        private_key_path: str,
        server_name: str,
        wordlist: Any,
        manual_orgs: Optional[List[str]] = None,
        discover_via_api: bool = True,
        include_public: bool = False,
    ) -> Dict[str, Any]:
        """
        Discover private repositories accessible with the given key using plugins.

        Args:
            private_key_path: Path to SSH private key
            server_name: Server to discover repositories on
            wordlist: Path to a wordlist file with candidate repository
                names, or an already-resolved list of names (PLAN 6.3/6.7 —
                the CLI merges discovery files, the bundled seed list and
                generated candidates before calling this)
            manual_orgs: Org names supplied by the user (merged with discovery)
            discover_via_api: When False, skip automatic org discovery

        Returns:
            Dictionary with repository discovery results
        """
        if server_name.lower() not in self.providers:
            raise ValueError(
                f"Unsupported server: {server_name}. "
                f"Supported: {list(self.providers.keys())}"
            )

        provider = self.providers[server_name.lower()]

        # Wordlist: an already-resolved list of names, or a file path
        if isinstance(wordlist, list):
            repo_names = wordlist
        else:
            try:
                with open(wordlist, "r") as f:
                    repo_names = [line.strip() for line in f if line.strip()]
            except FileNotFoundError:
                raise FileNotFoundError(f"Wordlist not found: {wordlist}")

        # Use the provider's repository discovery method
        return cast(
            Dict[str, Any],
            await provider.discover_repositories(
                private_key_path,
                repo_names,
                manual_orgs,
                discover_via_api,
                include_public,
            ),
        )

    async def cleanup(self) -> None:
        """Clean up resources from all providers."""
        cleanup_tasks = []
        for provider in self.providers.values():
            if hasattr(provider, "cleanup"):
                cleanup_tasks.append(provider.cleanup())

        if cleanup_tasks:
            await asyncio.gather(*cleanup_tasks, return_exceptions=True)
