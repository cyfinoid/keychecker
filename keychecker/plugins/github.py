"""
GitHub-specific provider plugin for KeyChecker.
"""

import asyncio
import re
import time
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import quote

import aiohttp

from .base import (
    BaseGitProvider,
    ServerConfig,
    build_repo_url,
    custom_server_display_name,
)


class GitHubProvider(BaseGitProvider):
    """GitHub-specific provider implementation."""

    def __init__(
        self,
        timeout: int = 5,
        concurrency: int = 10,
        api_token: Optional[str] = None,
        show_progress: bool = True,
    ):
        """Initialize GitHub provider."""
        config = ServerConfig(
            name="github", hostname="github.com", port=22, username="git"
        )
        # HTTPS base for anonymous public-repo probes (PLAN 6.2)
        config.https_base = "https://github.com"
        super().__init__(config, timeout, concurrency, show_progress)
        self.api_token = api_token
        self.api_base_url: str = "https://api.github.com"
        self._session: Optional[aiohttp.ClientSession] = None
        # Set by _get_user_organizations_via_api when GitHub rate-limits the
        # request even after the one bounded retry (PLAN 6.1).
        self.rate_limited = False

    ORG_DISCOVERY_CAPABILITY = "api"

    def _match_success(
        self, output: str, output_lower: str
    ) -> Optional[Dict[str, Any]]:
        """GitHub greets with "Hi <username>!" (fallback: auth-success text)."""
        if "hi " in output_lower and "successfully authenticated" in output_lower:
            match = re.search(r"Hi (.+)!", output, re.IGNORECASE)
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
        Discover GitHub organizations the user belongs to.

        Uses GitHub API, falls back to heuristic approach on failure.
        """
        # Try API-based discovery first
        try:
            api_orgs = await self._get_user_organizations_via_api(username)
            if api_orgs:
                return api_orgs
        except Exception:
            # Fall back to heuristic approach if API fails
            pass  # nosec B110

        # Fallback: Heuristic approach
        return await self._discover_organizations_heuristic(private_key_path, username)

    async def _get_user_organizations_via_api(self, username: str) -> List[str]:
        """
        Get user's public organizations via GitHub API.

        Rate-limit aware (PLAN 6.1): on 403/429, waits once per the
        ``Retry-After`` / ``X-RateLimit-Reset`` headers (bounded at 60s)
        and retries; a second hit gives up and flags ``self.rate_limited``
        so callers can report honest, possibly-incomplete results.
        """
        self.rate_limited = False
        url = f"{self.api_base_url}/users/{username}/orgs"
        headers = {
            "Accept": "application/vnd.github.v3+json",
            "User-Agent": "KeyChecker/1.0.0",
        }

        if self.api_token:
            headers["Authorization"] = f"token {self.api_token}"

        attempt = 0
        limited_seen = False
        while True:
            try:
                if not self._session:
                    timeout = aiohttp.ClientTimeout(total=self.timeout)
                    self._session = aiohttp.ClientSession(timeout=timeout)

                async with self._session.get(url, headers=headers) as response:
                    if response.status == 200:
                        orgs_data = await response.json()
                        return [org["login"] for org in orgs_data if "login" in org]
                    elif response.status == 404:
                        # User not found or organizations not public
                        return []
                    elif response.status in (403, 429) and attempt == 0:
                        # Consume the single retry regardless of header
                        # availability — a 429 without usable headers must
                        # fall through to the honest rate_limited result on
                        # the next pass, not spin forever.
                        attempt += 1
                        limited_seen = True
                        wait = self._rate_limit_wait(response.headers)
                        if wait is not None:
                            await asyncio.sleep(wait)
                            continue
                    else:
                        # Other error, or still rate-limited after the retry
                        self.rate_limited = response.status in (403, 429)
                        return []

            except Exception:
                # Network error or other issue — keep the rate-limit signal
                # if one was observed before the failure (fresh-eyes: the
                # retry request itself can fail on a broken network).
                self.rate_limited = limited_seen
                return []

    _RATE_LIMIT_MAX_WAIT_SECONDS = 60.0

    @staticmethod
    def _rate_limit_wait(headers: Any) -> Optional[float]:
        """
        Seconds to wait before one bounded retry, read from ``Retry-After``
        (seconds) or ``X-RateLimit-Reset`` (epoch seconds); ``None`` when
        neither header is usable. The wait is capped at 60s.
        """
        retry_after = headers.get("Retry-After")
        if retry_after:
            try:
                wait = float(retry_after)
                if wait >= 0:
                    return min(wait, GitHubProvider._RATE_LIMIT_MAX_WAIT_SECONDS)
            except ValueError:
                pass
        reset = headers.get("X-RateLimit-Reset")
        if reset:
            try:
                wait = max(0.0, float(reset) - time.time())
                return min(wait, GitHubProvider._RATE_LIMIT_MAX_WAIT_SECONDS)
            except ValueError:
                pass
        return None

    async def discover_organizations_only(
        self,
        private_key_path: str,
        manual_orgs: Optional[List[str]] = None,
        discover_via_api: bool = True,
    ) -> Dict[str, Any]:
        """
        Discover organizations for the key owner without testing repositories.
        Override to include GitHub API-specific information.
        """
        manual_orgs = manual_orgs or []
        # aiohttp is a hard dependency, so the API path is always available;
        # the field stays in the JSON for backward compatibility.
        api_available = True
        api_token_provided = bool(self.api_token)
        try:
            # Step 1: Identify username
            username = await self.identify_user(private_key_path)
            if not username and not manual_orgs:
                return {
                    "server": self.config.name,
                    "username": None,
                    "organizations": [],
                    "manual_organizations": [],
                    "discovery_method": None,
                    "org_discovery_capability": self.ORG_DISCOVERY_CAPABILITY,
                    "org_discovery_note": None,
                    "api_available": api_available,
                    "api_token_provided": api_token_provided,
                    "error": "Could not identify username from key validation",
                }

            # Step 2: Discover organizations (unless disabled)
            discovered: List[str] = []
            base_method: Optional[str] = None
            if discover_via_api and username:
                base_method = "heuristic"
                # Try API-based discovery first
                try:
                    api_orgs = await self._get_user_organizations_via_api(username)
                    if api_orgs:
                        discovered = api_orgs
                        base_method = "api"
                except Exception:
                    # Fall back to heuristic approach if API fails
                    pass  # nosec B110

                # If API didn't work, try heuristic
                if not discovered:
                    discovered = await self._discover_organizations_heuristic(
                        private_key_path, username
                    )

            organizations = self._merge_orgs(manual_orgs, discovered)
            discovery_method = self._org_discovery_method(
                base_method, manual_orgs, discover_via_api
            )

            rate_note = None
            if self.rate_limited:
                rate_note = (
                    "GitHub API rate limited or forbidden — organization "
                    "results may be incomplete; provide --github-token or "
                    "retry later"
                )

            return {
                "server": self.config.name,
                "username": username,
                "organizations": organizations,
                "manual_organizations": list(manual_orgs),
                "discovery_method": discovery_method,
                "org_discovery_capability": self.ORG_DISCOVERY_CAPABILITY,
                "org_discovery_note": rate_note,
                "rate_limited": self.rate_limited,
                "api_available": api_available,
                "api_token_provided": api_token_provided,
                "error": None,
            }

        except Exception as e:
            return {
                "server": self.config.name,
                "username": None,
                "organizations": [],
                "manual_organizations": list(manual_orgs),
                "discovery_method": None,
                "org_discovery_capability": self.ORG_DISCOVERY_CAPABILITY,
                "org_discovery_note": None,
                "api_available": api_available,
                "api_token_provided": api_token_provided,
                "error": str(e),
            }

    async def test_repository_access(
        self, private_key_path: str, owner: str, repo_name: str
    ) -> bool:
        """
        Test if a GitHub repository is accessible with the given key.
        """
        repo_url = build_repo_url(self.config, owner, repo_name)
        return await self._run_git_ls_remote(private_key_path, repo_url)

    async def discover_repositories(
        self,
        private_key_path: str,
        repo_names: List[str],
        manual_orgs: Optional[List[str]] = None,
        discover_via_api: bool = True,
        include_public: bool = False,
    ) -> Dict[str, Any]:
        """
        GitHub-specific repository discovery with enhanced features.
        """
        # Use the base implementation but add GitHub-specific enhancements
        results = await super().discover_repositories(
            private_key_path, repo_names, manual_orgs, discover_via_api, include_public
        )

        # Add GitHub-specific metadata
        results["provider"] = "github"
        # aiohttp is a hard dependency; field kept for JSON compatibility.
        results["api_available"] = True
        results["api_token_provided"] = self.api_token is not None

        # Describe how the org list was assembled: manual-supplied orgs vs
        # auto-discovered (api/heuristic), or a combination of both.
        manual = results.get("manual_organizations", [])
        discovered_present = any(
            org not in manual for org in results.get("organizations", [])
        )
        if discover_via_api:
            base_method = "api" if discovered_present else "heuristic"
        else:
            base_method = None
        results["discovery_method"] = self._org_discovery_method(
            base_method, manual, discover_via_api
        )

        # GitHub-specific repository categorization
        if results["accessible_repositories"]:
            for repo in results["accessible_repositories"]:
                # Add GitHub-specific metadata
                repo["web_url"] = f"https://github.com/{repo['full_name']}"
                repo["clone_url_https"] = f"https://github.com/{repo['full_name']}.git"
                repo["clone_url_ssh"] = repo["url"]

        return results

    # ------------------------------------------------------------------
    # Commit-signing key check
    # ------------------------------------------------------------------
    # GitHub keeps SSH keys in two independent lists: "authentication"
    # keys (used for git over SSH) and "signing" keys (used to sign
    # commits/tags). A key stolen from a developer may be registered only
    # as a signing key, so SSH validation alone cannot tell whether it can
    # forge signed commits. The public REST endpoint
    # ``GET /users/{username}/ssh_signing_keys`` is accessible without
    # authentication and returns ``{id, key, title, created_at}`` items;
    # the key being tested is compared locally (never transmitted).
    _SIGNING_KEYS_PER_PAGE = 100

    @staticmethod
    def _public_key_blob(key: Optional[str]) -> Optional[str]:
        """Return the base64 key blob from an OpenSSH public key line.

        Comments and surrounding whitespace are ignored, so a key
        registered on GitHub (``ssh-ed25519 AAAA...``) matches the same
        key derived locally even when one side carries a comment.
        """
        if not key:
            return None
        parts = key.strip().split()
        if len(parts) < 2 or not parts[1]:
            return None
        return parts[1]

    def _api_headers(self) -> Dict[str, str]:
        """Standard GitHub API headers, with token auth when configured."""
        headers = {
            "Accept": "application/vnd.github.v3+json",
            "User-Agent": "KeyChecker/1.0.0",
        }
        if self.api_token:
            headers["Authorization"] = f"token {self.api_token}"
        return headers

    async def _github_get(self, url: str) -> Tuple[int, Any, Optional[str]]:
        """GET ``url`` from the GitHub API.

        Returns ``(status, json_body, error)``. ``status`` is ``0`` when
        the request itself failed (network/timeout); ``error`` carries a
        short human-readable reason in that case. A non-JSON 200 body
        yields ``(200, None, "invalid JSON response")``.
        """
        try:
            if not self._session:
                timeout = aiohttp.ClientTimeout(total=self.timeout)
                self._session = aiohttp.ClientSession(timeout=timeout)
            async with self._session.get(url, headers=self._api_headers()) as response:
                if response.status != 200:
                    return response.status, None, None
                try:
                    return 200, await response.json(), None
                except Exception:
                    return 200, None, "invalid JSON response"
        except Exception as e:
            return 0, None, f"request failed: {e}"

    async def check_signing_key(
        self, public_key: str, username: Optional[str] = None
    ) -> Dict[str, Any]:
        """Check whether ``public_key`` is a GitHub commit-signing key.

        Args:
            public_key: OpenSSH public key line derived from the private
                key being analyzed (the key material is compared locally
                and is never sent to GitHub).
            username: GitHub login to check against. When omitted, a
                configured API token is used to resolve the token owner
                via ``GET /user`` (and, if that fails, the authenticated
                ``GET /user/ssh_signing_keys`` endpoint is used directly).

        Returns:
            Dictionary with:
            - ``checked``: True when the API gave a definitive answer
            - ``is_signing_key``: True/False, or None when not checked
            - ``username``: account the check was performed against
            - ``matches``: matching signing-key metadata (id/title/created_at)
            - ``source``: ``"public"`` or ``"token"`` endpoint used
            - ``error``: reason the check could not be completed, else None
        """
        result: Dict[str, Any] = {
            "checked": False,
            "is_signing_key": None,
            "username": username,
            "matches": [],
            "source": None,
            "error": None,
        }

        wanted_blob = self._public_key_blob(public_key)
        if wanted_blob is None:
            result["error"] = "No public key available to check"
            return result

        target_username = username
        if not target_username and self.api_token:
            # Resolve the token owner so the public (unscoped) endpoint
            # can be used — classic tokens need the read:ssh_signing_key
            # scope for /user/ssh_signing_keys, which most tokens lack.
            status, data, _ = await self._github_get(f"{self.api_base_url}/user")
            if status == 200 and isinstance(data, dict) and data.get("login"):
                target_username = data["login"]
                result["username"] = target_username

        if target_username:
            url = (
                f"{self.api_base_url}/users/{quote(str(target_username), safe='')}"
                f"/ssh_signing_keys?per_page={self._SIGNING_KEYS_PER_PAGE}"
            )
            source = "public"
        elif self.api_token:
            url = (
                f"{self.api_base_url}/user/ssh_signing_keys"
                f"?per_page={self._SIGNING_KEYS_PER_PAGE}"
            )
            source = "token"
        else:
            result["error"] = (
                "no GitHub username discovered; pass --github-user or --github-token"
            )
            return result

        status, data, error = await self._github_get(url)
        if status == 200 and isinstance(data, list):
            matches: List[Dict[str, Any]] = []
            for item in data:
                if not isinstance(item, dict):
                    continue
                if self._public_key_blob(item.get("key")) == wanted_blob:
                    matches.append(
                        {
                            "id": item.get("id"),
                            "title": item.get("title"),
                            "created_at": item.get("created_at"),
                        }
                    )
            result["checked"] = True
            result["is_signing_key"] = bool(matches)
            result["matches"] = matches
            result["source"] = source
            return result

        if status == 404 and target_username and source == "public":
            result["error"] = f"GitHub user not found: {target_username}"
        elif status in (403, 429):
            result["error"] = (
                "GitHub API rate limited or forbidden; provide "
                "--github-token or retry later"
            )
        elif status == 401:
            result["error"] = "GitHub API returned HTTP 401 (invalid token)"
        elif status == 0:
            result["error"] = error or "GitHub API request failed"
        elif status == 200:
            result["error"] = error or "invalid GitHub API response"
        else:
            result["error"] = f"GitHub API returned HTTP {status}"
        return result

    async def cleanup(self) -> None:
        """Clean up resources like HTTP sessions."""
        if self._session:
            await self._session.close()
            self._session = None


class GitHubEnterpriseProvider(GitHubProvider):
    """Self-hosted GitHub Enterprise Server provider.

    Reuses GitHub's SSH banner handling (inherited ``validate_key`` /
    ``identify_user`` are config-driven), but all ``api.github.com``-backed
    discovery is disabled: organization discovery works only with manual
    ``--org`` entries and repository access is tested with ``git ls-remote``
    against the instance host, never against github.com.
    """

    # github.com's org API does not exist on arbitrary GHE instances and
    # tokens are force-cleared — never report the inherited "api" capability
    # (PLAN 5.1 fresh-eyes finding: honest capability metadata).
    ORG_DISCOVERY_CAPABILITY = "none"

    def __init__(
        self,
        hostname: str,
        port: int = 22,
        username: str = "git",
        timeout: int = 5,
        concurrency: int = 10,
        show_progress: bool = True,
    ):
        """Initialize a GitHub Enterprise provider for a custom host."""
        config = ServerConfig(
            name=custom_server_display_name("github", hostname, port),
            hostname=hostname,
            port=port,
            username=username,
        )
        # Bypass GitHubProvider.__init__ so the api.github.com session is
        # never wired up for a non-GitHub host. api_base_url points at the
        # instance itself but is inert: every API-backed discovery method is
        # overridden below with SSH-only variants.
        BaseGitProvider.__init__(self, config, timeout, concurrency, show_progress)
        self.api_token: Optional[str] = None
        self.api_base_url = f"https://{hostname}"
        self._session: Optional[aiohttp.ClientSession] = None

    async def check_signing_key(
        self, public_key: str, username: Optional[str] = None
    ) -> Dict[str, Any]:
        """GitHub.com signing-key check does not apply to Enterprise hosts.

        The inherited implementation would query ``https://{hostname}``
        with github.com's URL layout (and Enterprise tokens are
        force-cleared), so report honestly that the check was not run.
        """
        return {
            "checked": False,
            "is_signing_key": None,
            "username": username,
            "matches": [],
            "source": None,
            "error": (
                "GitHub commit-signing key check is not supported for "
                "GitHub Enterprise targets"
            ),
        }

    async def discover_organizations(
        self, private_key_path: str, username: str
    ) -> List[str]:
        """No API discovery for GitHub Enterprise; manual orgs only."""
        return []

    async def discover_organizations_only(
        self,
        private_key_path: str,
        manual_orgs: Optional[List[str]] = None,
        discover_via_api: bool = True,
    ) -> Dict[str, Any]:
        """Use the base (SSH-only) org discovery, not GitHub's API variant."""
        return await BaseGitProvider.discover_organizations_only(
            self, private_key_path, manual_orgs, discover_via_api
        )

    async def discover_repositories(
        self,
        private_key_path: str,
        repo_names: List[str],
        manual_orgs: Optional[List[str]] = None,
        discover_via_api: bool = True,
        include_public: bool = False,
    ) -> Dict[str, Any]:
        """Use the base (SSH-only) repository discovery, not GitHub's variant."""
        return await BaseGitProvider.discover_repositories(
            self,
            private_key_path,
            repo_names,
            manual_orgs,
            discover_via_api,
            include_public,
        )

    async def test_repository_access(
        self, private_key_path: str, owner: str, repo_name: str
    ) -> bool:
        """Test repository access against the Enterprise instance host."""
        repo_url = build_repo_url(self.config, owner, repo_name)
        return await self._run_git_ls_remote(private_key_path, repo_url)
