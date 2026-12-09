"""
Base plugin interface for Git hosting providers.
"""

import asyncio
import os
import re
import shlex
import sys
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import ClassVar, Dict, Any, List, Optional, Tuple

from tqdm import tqdm

# ``UseKeychain`` is a macOS-only OpenSSH option. On Linux and other platforms
# the ssh client rejects unknown options with
# "command-line: line 0: Bad configuration option: usekeychain", which aborts
# the handshake before authentication and surfaces as a false "authentication
# failed". Only emit the option when running on macOS.
_IS_MACOS = sys.platform == "darwin"


@dataclass
class ServerConfig:
    """Configuration for a Git server."""

    name: str
    hostname: str
    port: int = 22
    username: str = "git"
    # HTTPS base for anonymous public-repo probes (PLAN 6.2); None = the
    # provider's HTTPS layout is unknown and public filtering is skipped.
    https_base: Optional[str] = None
    # PLAN 6.8: honor ~/.ssh/config (aliases, ProxyJump/ProxyCommand, per-host
    # users) for custom --server/--servers-file targets. Opt-in via
    # --use-ssh-config; the host-key posture is unchanged either way.
    use_ssh_config: bool = False


def custom_server_display_name(server_type: str, hostname: str, port: int = 22) -> str:
    """Build the registry/display name for a custom server target.

    Format: ``TYPE-HOSTNAME`` with ``:PORT`` appended when the port is not
    22 (e.g. ``gitlab-git.corp.example.com:2222``). The dashed form can
    never collide with the built-in provider names, which contain no
    dashes. Single source of truth: custom provider classes use this for
    their ``ServerConfig.name`` and ``ServerValidator.add_custom_servers``
    uses it as the registry key.
    """
    name = f"{server_type}-{hostname}"
    if port != 22:
        name += f":{port}"
    return name


def build_repo_url(
    config: ServerConfig,
    owner: str,
    repo_name: str,
    path_template: str = "{owner}/{repo}.git",
    login_user: Optional[str] = None,
) -> str:
    """Build a git clone URL for ``owner/repo`` on the given server config.

    scp-style syntax (``user@host:owner/repo.git``) cannot carry a port, so
    when the server runs on a non-default port the ``ssh://`` URL form is
    used instead (``ssh://user@host:port/owner/repo.git``), which carries
    the port authoritatively. ``git ls-remote`` accepts both forms.

    ``path_template`` reshapes the path (e.g. ``"{owner}/{repo}"`` without
    the ``.git`` suffix, ``"~{owner}/{repo}"`` for SourceHut, or Azure
    DevOps' ``"v3/{owner}/{repo}"`` — where ``owner`` is the compound
    ``organization/project``).

    ``login_user`` overrides the URL's account, for providers whose
    documented URL convention differs from ``config.username`` (Assembla:
    SSH login ``Git``, clone URLs use ``git@``).
    """
    path = path_template.format(owner=owner, repo=repo_name)
    user = login_user if login_user is not None else config.username
    if config.port != 22:
        return f"ssh://{user}@{config.hostname}:{config.port}/{path}"
    return f"{user}@{config.hostname}:{path}"


class BaseGitProvider(ABC):
    """Abstract base class for Git hosting provider plugins."""

    # Shared banner classification (PLAN 4.2 template method). Subclasses
    # keep only their success logic — override ``_match_success`` (or set
    # ``_SUCCESS_PATTERNS`` for the plain "banner contains X" case) — while
    # the denied / unreachable / unknown-error ordering lives here once.
    # Fragments are matched against the lowercased combined banner output.
    _DENIED_PATTERNS: ClassVar[List[str]] = [
        "permission denied (publickey)",
        "permission denied for user",
        "authentication failed",
        "publickey authentication failed",
    ]
    _UNREACHABLE_PATTERNS: ClassVar[List[str]] = [
        "connection refused",
        "connection timed out",
        "network is unreachable",
    ]
    _SUCCESS_PATTERNS: ClassVar[List[str]] = []

    def __init__(
        self,
        config: ServerConfig,
        timeout: int = 5,
        concurrency: int = 10,
        show_progress: bool = True,
    ):
        """
        Initialize the provider plugin.

        Args:
            config: Server configuration
            timeout: Connection timeout in seconds
            concurrency: Maximum concurrent connections
            show_progress: Whether to show progress bars
        """
        self.config = config
        self.timeout = timeout
        self.concurrency = concurrency
        self.semaphore = asyncio.Semaphore(concurrency)
        self.show_progress = show_progress
        self._progress_enabled = show_progress

    # Organization-discovery capability (PLAN 5.1) — drives honest JSON
    # reporting instead of silent empty lists:
    #   "api"            public API, works without credentials (GitHub)
    #   "heuristic"      probe-based guessing (Hugging Face)
    #   "token-required" API endpoint exists but needs a token
    #                    (Gitea/Forgejo family, Gitee)
    #   "none"           not available (documented limitation)
    ORG_DISCOVERY_CAPABILITY: ClassVar[str] = "none"

    def _auto_discovery_blocker(self) -> Optional[str]:
        """
        Return a human-readable reason auto-discovery must not run, or
        ``None`` when it may proceed. Shared by ``discover_organizations_only``
        and ``discover_repositories`` so both paths honor the capability gate.
        """
        capability = self.ORG_DISCOVERY_CAPABILITY
        if capability == "none":
            return (
                f"Automatic organization discovery is not supported "
                f"by {self.config.name}"
            )
        if capability == "token-required" and not getattr(self, "api_token", None):
            return (
                f"{self.config.name} requires an API token for organization discovery"
            )
        return None

    def _match_success(
        self, output: str, output_lower: str
    ) -> Optional[Dict[str, Any]]:
        """
        Return a result-dict update when the banner indicates successful
        authentication, or ``None`` when it does not.

        Default: any ``_SUCCESS_PATTERNS`` fragment matches → authenticated,
        with the username extracted by the shared banner heuristics when the
        banner carries one. Providers with structured banners (GitLab-style
        greetings, anonymous handling, two-tier fallbacks) override this.
        """
        if any(pattern in output_lower for pattern in self._SUCCESS_PATTERNS):
            update: Dict[str, Any] = {"authenticated": True}
            username = self._extract_username_from_banner(output)
            if username:
                update["username"] = username
            return update
        return None

    async def validate_key(self, private_key_path: str) -> Dict[str, Any]:
        """
        Validate SSH key against the server (shared decision tree).

        Classification order — preserved from the original per-provider
        implementations: success → denied → unreachable → nonzero exit.

        Args:
            private_key_path: Path to SSH private key

        Returns:
            Dictionary with validation results including username if available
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

        success = self._match_success(output, output_lower)
        if success is not None:
            result.update(success)
        elif any(pattern in output_lower for pattern in self._DENIED_PATTERNS):
            result["error"] = "Authentication failed - key not authorized"
        elif any(pattern in output_lower for pattern in self._UNREACHABLE_PATTERNS):
            result["reachable"] = False
            result["error"] = (
                f"Connection failed - {output.split()[0] if output else 'unknown'}"
            )
        elif exit_code != 0:
            result["error"] = "Authentication failed - unknown error"

        return result

    async def identify_user(self, private_key_path: str) -> Optional[str]:
        """
        Identify the username associated with the private key via the
        provider's validation banner.
        """
        validation_result = await self.validate_key(private_key_path)
        return validation_result.get("username")

    async def _discover_organizations_heuristic(
        self, private_key_path: str, username: str
    ) -> List[str]:
        """
        Discover organizations heuristically (shared helper, PLAN 4.4).

        Generates candidate org names from the username and probes each with
        common repository names via ``test_repository_access`` (which is
        polymorphic — each provider tests its own URL shape).
        """
        organizations = []

        # Common organization patterns based on username
        common_patterns = [
            f"{username}-org",
            f"{username}org",
            username.replace("-", ""),
            username.replace("_", ""),
            f"{username}-team",
            f"{username}-dev",
            f"{username}-company",
        ]

        # Test if these organizations exist by trying common repository names
        sem = asyncio.Semaphore(5)  # Lower concurrency for org discovery

        async def test_organization(org_name: str) -> None:
            """Test if an organization exists and is accessible."""
            async with sem:
                # Try common repository names that organizations often have
                test_repos = [
                    ".github",
                    "README",
                    "docs",
                    "documentation",
                    "website",
                    "profile",
                ]

                for repo in test_repos:
                    try:
                        accessible = await self.test_repository_access(
                            private_key_path, org_name, repo
                        )
                        if accessible:
                            organizations.append(org_name)
                            break  # Found one accessible repo, org exists
                    except Exception:
                        continue  # Try next repo  # nosec B112

        # Test common patterns concurrently
        tasks = [test_organization(org) for org in common_patterns]
        await asyncio.gather(*tasks, return_exceptions=True)

        return organizations

    async def discover_organizations(
        self, private_key_path: str, username: str
    ) -> List[str]:
        """
        Discover organizations the user belongs to (base default: none).

        Providers with a real capability ("api" / "heuristic" /
        "token-required" via ``ORG_DISCOVERY_CAPABILITY``) override this.
        Auto-discovery is skipped entirely for capability ``"none"`` and
        for ``"token-required"`` without a token — see
        ``discover_organizations_only`` for the honest JSON reporting.
        """
        return []

    async def _fetch_json(
        self, url: str, headers: Optional[Dict[str, str]] = None
    ) -> Any:
        """
        GET ``url`` and return the parsed JSON body (shared API helper).

        Returns ``None`` for 404 (resource absent) and for request failures —
        callers treat that as "nothing discoverable", mirroring the GitHub
        provider's existing API error handling. Any other non-200 response
        raises ``RuntimeError`` (surfaces as an error upstream or is caught
        by the caller's fallback logic).
        """
        import aiohttp  # deferred: only imported when an API call is made

        try:
            timeout = aiohttp.ClientTimeout(total=self.timeout)
            async with aiohttp.ClientSession(timeout=timeout) as session:
                async with session.get(url, headers=headers) as response:
                    if response.status == 200:
                        return await response.json()
                    if response.status == 404:
                        return None
                    raise RuntimeError(f"API returned HTTP {response.status}")
        except RuntimeError:
            raise
        except Exception:
            # Network/parse failures behave like "nothing discoverable".
            return None

    async def _fetch_gitea_family_orgs(
        self, api_base: str, username: str, token: str
    ) -> List[str]:
        """
        List org memberships via the Gitea/Forgejo v1 API (PLAN 5.2).

        Endpoint: ``GET {api_base}/api/v1/users/{username}/orgs`` — verified
        2026-12-03 against gitea.com and codeberg.org: route exists but
        returns 401 without credentials, so this helper is only called when
        a token is supplied (``Authorization: token <token>``). Org names
        come from the ``username`` field of each object (``login`` accepted
        as a fallback for API variants).
        """
        url = f"{api_base}/api/v1/users/{username}/orgs"
        data = await self._fetch_json(url, headers={"Authorization": f"token {token}"})
        if not isinstance(data, list):
            return []
        names: List[str] = []
        for org in data:
            if isinstance(org, dict):
                name = org.get("username") or org.get("login")
                if name:
                    names.append(name)
        return names

    @staticmethod
    def _merge_orgs(manual_orgs: List[str], discovered_orgs: List[str]) -> List[str]:
        """Merge manually supplied and discovered orgs, deduped, manual first.

        Order is preserved and duplicates are dropped so a manually supplied org
        that is also found via discovery is only tested once.
        """
        merged: List[str] = []
        seen = set()
        for org in list(manual_orgs) + list(discovered_orgs):
            if org and org not in seen:
                seen.add(org)
                merged.append(org)
        return merged

    @staticmethod
    def _org_discovery_method(
        base_method: Optional[str], manual_orgs: List[str], discover_via_api: bool
    ) -> Optional[str]:
        """Describe how the final org list was assembled for display.

        ``base_method`` is the method used for auto-discovered orgs (e.g.
        ``"heuristic"`` or ``"api"``), or ``None`` when discovery was skipped.
        """
        discovered_method = base_method if discover_via_api else None
        if manual_orgs:
            return f"manual+{discovered_method}" if discovered_method else "manual"
        return discovered_method

    async def discover_organizations_only(
        self,
        private_key_path: str,
        manual_orgs: Optional[List[str]] = None,
        discover_via_api: bool = True,
    ) -> Dict[str, Any]:
        """
        Discover organizations for the key owner without testing repositories.

        Args:
            private_key_path: Path to SSH private key
            manual_orgs: Org names supplied by the user; merged with (or used in
                place of) auto-discovered orgs.
            discover_via_api: When False, skip automatic org discovery and use
                only ``manual_orgs``.

        Returns:
            Dictionary with organization discovery results
        """
        manual_orgs = manual_orgs or []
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
                    "error": "Could not identify username from key validation",
                }

            # Step 2: Discover organizations (unless disabled) and merge with
            # manual. Auto-discovery runs only when the provider actually has
            # a capability — otherwise the JSON carries an honest note
            # instead of a silent empty list (PLAN 5.1/5.3).
            discovered: List[str] = []
            org_note: Optional[str] = None
            ran_auto = False
            if discover_via_api and username:
                blocker = self._auto_discovery_blocker()
                if blocker is not None:
                    org_note = blocker
                else:
                    discovered = await self.discover_organizations(
                        private_key_path, username
                    )
                    ran_auto = True
            organizations = self._merge_orgs(manual_orgs, discovered)

            # Determine discovery method (this will be overridden by specific
            # providers to distinguish api vs heuristic). The heuristic label
            # only applies when auto-discovery actually ran.
            discovery_method = self._org_discovery_method(
                "heuristic" if ran_auto else None, manual_orgs, discover_via_api
            )

            return {
                "server": self.config.name,
                "username": username,
                "organizations": organizations,
                "manual_organizations": list(manual_orgs),
                "discovery_method": discovery_method,
                "org_discovery_capability": self.ORG_DISCOVERY_CAPABILITY,
                "org_discovery_note": org_note,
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
                "error": str(e),
            }

    @abstractmethod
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
        pass

    async def _is_public_repo(self, owner: str, repo_name: str) -> bool:
        """
        Anonymous HTTPS reachability probe (PLAN 6.2).

        Runs ``git ls-remote`` against
        ``{config.https_base}/{owner}/{repo_name}`` with credential prompts
        hard-disabled (``GIT_TERMINAL_PROMPT=0``, ``GIT_ASKPASS=echo``):
        exit 0 means the repository is readable by anyone — public — and
        there is no point reporting it as a key-derived finding.

        Only called when ``config.https_base`` is set (providers whose
        HTTPS layout is unknown are never filtered — fail-open to keeping
        the repo in the results).
        """
        url = f"{self.config.https_base}/{owner}/{repo_name}"
        try:
            proc = await asyncio.create_subprocess_exec(
                "git",
                "ls-remote",
                url,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                env={
                    "GIT_TERMINAL_PROMPT": "0",
                    "GIT_ASKPASS": "echo",
                    "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
                },
            )
            await asyncio.wait_for(proc.communicate(), timeout=self.timeout * 2)
            return proc.returncode == 0
        except Exception:
            # Unreachable/timeout during the public probe -> treat as
            # not-public (keep the finding). Fail-open to the key result.
            return False

    async def discover_repositories(
        self,
        private_key_path: str,
        repo_names: List[str],
        manual_orgs: Optional[List[str]] = None,
        discover_via_api: bool = True,
        include_public: bool = False,
    ) -> Dict[str, Any]:
        """
        Discover accessible repositories using the provided wordlist.

        This is a default implementation that can be overridden by specific providers.

        Args:
            private_key_path: Path to SSH private key
            repo_names: List of repository names to test
            manual_orgs: Org names supplied by the user; merged with (or used in
                place of) auto-discovered orgs as additional repository owners.
            discover_via_api: When False, skip automatic org discovery and use
                only ``manual_orgs`` as extra owners.

        Returns:
            Dictionary with repository discovery results
        """
        manual_orgs = manual_orgs or []
        results: Dict[str, Any] = {
            "server": self.config.name,
            "username": None,
            "organizations": [],
            "manual_organizations": list(manual_orgs),
            "accessible_repositories": [],
            "public_repositories_skipped": [],
            "wordlist_size": len(repo_names),
            "total_attempts": 0,
            "successful_attempts": 0,
            "failed_attempts": 0,
            "errors": [],
        }
        # Type assertions to help mypy
        results["total_attempts"] = 0
        results["successful_attempts"] = 0
        results["failed_attempts"] = 0
        results["errors"] = []
        results["accessible_repositories"] = []

        try:
            # Step 1: Identify username
            username = await self.identify_user(private_key_path)
            results["username"] = username

            if not username and not manual_orgs:
                results["errors"].append(
                    "Could not identify username from key validation"
                )
                return results

            # Step 2: Discover organizations (unless disabled) and merge with manual
            discovered: List[str] = []
            if discover_via_api and username and self._auto_discovery_blocker() is None:
                discovered = await self.discover_organizations(
                    private_key_path, username
                )
            organizations = self._merge_orgs(manual_orgs, discovered)
            results["organizations"] = organizations

            # Step 3: Test repositories for each target separately. When the
            # username could not be identified we still test the manual orgs.
            targets = ([username] if username else []) + organizations

            async def test_target_repositories(
                owner: str, target_index: int
            ) -> List[Dict[str, Any]]:
                """Test repositories for a specific owner."""
                accessible_repos = []
                target_attempts = 0  # Local counter for this target

                # Create individual progress bar for this target
                pbar = None
                if self._progress_enabled:
                    pbar = tqdm(
                        total=len(repo_names),
                        desc=f"Testing {owner} repositories",
                        unit="repo",
                        leave=True,  # Keep the progress bar visible
                        dynamic_ncols=True,
                        ncols=80,
                    )

                try:
                    for repo_name in repo_names:
                        async with self.semaphore:
                            try:
                                accessible = await self.test_repository_access(
                                    private_key_path, owner, repo_name
                                )
                                if accessible:
                                    # Public-repo filtering (PLAN 6.2): a
                                    # repo readable anonymously is public —
                                    # probing it adds nothing. Skipped unless
                                    # --include-public. Only runs for
                                    # providers with a known HTTPS base.
                                    if (
                                        not include_public
                                        and self.config.https_base
                                        and await self._is_public_repo(owner, repo_name)
                                    ):
                                        results["public_repositories_skipped"].append(
                                            f"{owner}/{repo_name}"
                                        )
                                        # total_attempts is counted once in
                                        # the finally below — no bump here
                                        # (fresh-eyes fix: was double-counted).
                                        continue
                                    accessible_repos.append(
                                        {
                                            "owner": owner,
                                            "repository": repo_name,
                                            "full_name": f"{owner}/{repo_name}",
                                            "url": build_repo_url(
                                                self.config, owner, repo_name
                                            ),
                                            "type": (
                                                "user"
                                                if owner == username
                                                else "organization"
                                            ),
                                        }
                                    )
                                    results["successful_attempts"] += 1
                                else:
                                    results["failed_attempts"] += 1
                            except Exception as e:
                                results["failed_attempts"] += 1
                                results["errors"].append(
                                    f"Error testing {owner}/{repo_name}: {str(e)}"
                                )
                            finally:
                                results["total_attempts"] += 1
                                target_attempts += 1
                                if pbar:
                                    pbar.update(1)
                except Exception as e:
                    results["errors"].append(
                        f"Error testing {owner} repositories: {str(e)}"
                    )
                finally:
                    if pbar:
                        pbar.close()

                return accessible_repos

            # Test repositories for each target sequentially to show clear progress
            for target_index, owner in enumerate(targets):
                accessible_repos = await test_target_repositories(owner, target_index)
                results["accessible_repositories"].extend(accessible_repos)

        except Exception as e:
            results["errors"].append(f"Repository discovery failed: {str(e)}")

        return results

    async def _run_ssh_command(
        self, private_key_path: str, command: Optional[str] = None
    ) -> Tuple[int, str, str]:
        """
        Run SSH command against the server.

        Args:
            private_key_path: Path to SSH private key
            command: Optional command to run (None for connection test)

        Returns:
            Tuple of (exit_code, stdout, stderr)
        """
        cmd = [
            "ssh",
            "-i",
            private_key_path,
            "-T",  # Disable pseudo-terminal allocation
        ]
        if not self.config.use_ssh_config:
            # Default posture: ignore ~/.ssh/config entirely (PLAN 6.8
            # opt-in restores it for custom targets).
            cmd += [
                "-F",
                "/dev/null",
            ]
        cmd += [
            "-o",
            "StrictHostKeyChecking=no",
            "-o",
            "UserKnownHostsFile=/dev/null",
            "-o",
            f"ConnectTimeout={self.timeout}",
            "-o",
            "BatchMode=yes",
            "-o",
            "LogLevel=ERROR",
            "-o",
            "IdentitiesOnly=yes",  # Only use the specified key
            "-o",
            "PubkeyAuthentication=yes",
            "-o",
            "PasswordAuthentication=no",
            "-o",
            "KbdInteractiveAuthentication=no",
            "-o",
            "GSSAPIAuthentication=no",
            f"{self.config.username}@{self.config.hostname}",
        ]

        # Disable the macOS keychain, but only on macOS (see _IS_MACOS note).
        if _IS_MACOS:
            # Insert before the trailing "user@host" element.
            cmd[-1:-1] = ["-o", "UseKeychain=no"]

        if self.config.port != 22:
            cmd.extend(["-p", str(self.config.port)])

        if command:
            cmd.append(command)

        try:
            proc = await asyncio.create_subprocess_exec(
                *cmd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
            )

            stdout, stderr = await asyncio.wait_for(
                proc.communicate(), timeout=self.timeout * 2
            )

            return (
                # NOTE: `or -1` here would coerce a legitimate exit 0 into
                # the failure sentinel — guard only against None (process
                # somehow not finished after communicate()).
                proc.returncode if proc.returncode is not None else -1,
                stdout.decode("utf-8", errors="ignore"),
                stderr.decode("utf-8", errors="ignore"),
            )

        except asyncio.TimeoutError:
            return -1, "", f"Connection timeout after {self.timeout}s"
        except Exception as e:
            return -1, "", f"SSH command failed: {str(e)}"

    async def _run_git_ls_remote(self, private_key_path: str, repo_url: str) -> bool:
        """
        Test repository access using git ls-remote.

        Args:
            private_key_path: Path to SSH private key
            repo_url: Repository URL to test

        Returns:
            True if repository is accessible, False otherwise
        """
        try:
            proc = await asyncio.create_subprocess_exec(
                "git",
                "ls-remote",
                repo_url,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                env={
                    "GIT_SSH_COMMAND": (
                        f"ssh -i {shlex.quote(private_key_path)} -T "
                        + ("" if self.config.use_ssh_config else "-F /dev/null ")
                        + "-o StrictHostKeyChecking=no "
                        + "-o UserKnownHostsFile=/dev/null "
                        f"-o ConnectTimeout={self.timeout} "
                        f"-o IdentitiesOnly=yes "
                        # UseKeychain is macOS-only (see _IS_MACOS note).
                        f"{'-o UseKeychain=no ' if _IS_MACOS else ''}"
                        f"-o PubkeyAuthentication=yes -o PasswordAuthentication=no "
                        f"-o KbdInteractiveAuthentication=no -o GSSAPIAuthentication=no"
                    )
                },
            )

            stdout, stderr = await asyncio.wait_for(
                proc.communicate(), timeout=self.timeout * 2
            )

            return proc.returncode == 0

        except Exception:
            return False

    def _extract_username_from_banner(self, banner: str) -> Optional[str]:
        """
        Extract username from SSH banner using common patterns.

        Args:
            banner: SSH banner text

        Returns:
            Username if found, None otherwise
        """
        # Common username extraction patterns. The "authenticated as USER"
        # shape must be matched by its specific pattern first — the generic
        # fallback below is non-greedy and would otherwise capture the
        # literal word "as" (plan 1.7 follow-up).
        patterns = [
            r"Hi (\w+)!",
            r"Hello (\w+)",
            r"Welcome to .*, @?(\w+)!?",
            r"successfully authenticated as (\w+)",
            r"successfully authenticated.*?(\w+)",
        ]

        for pattern in patterns:
            match = re.search(pattern, banner, re.IGNORECASE)
            if match:
                return match.group(1)

        return None
