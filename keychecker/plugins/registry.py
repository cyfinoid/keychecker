"""
Provider registry — the single source of truth for built-in providers.

PLAN 4.1: adding a provider means adding the plugin module plus ONE
``ProviderSpec`` here. Everything else derives from this registry:

- ``cli.ALL_PROVIDERS`` / ``cli.DEFAULT_PROVIDERS`` (display order kept)
- ``ServerValidator``'s provider dict (no more 19 near-identical
  constructor blocks)
- the consistency tests (``tests/test_custom_server.py::TestTypeTablesConsistent``)

The ``username_extraction`` flag mirrors the README's Supported-Servers
table (True = the provider's banner reveals the account name; False =
key-confirmation only). Org-discovery capability metadata lands here in
Phase 5.
"""

from dataclasses import dataclass
from typing import Any, Dict, List

from .assembla import AssemblaProvider
from .azuredevops import AzureDevOpsProvider
from .bitbucket import BitbucketProvider
from .boltic import BolticProvider
from .codeberg import CodebergProvider
from .codeup import CodeupProvider
from .coding import CodingProvider
from .dataops import DataOpsProvider
from .framagit import FramagitProvider
from .gitflic import GitFlicProvider
from .gitverse import GitVerseProvider
from .gitea import GiteaProvider
from .gitee import GiteeProvider
from .github import GitHubProvider
from .gitlab import GitLabProvider
from .huggingface import HuggingFaceProvider
from .launchpad import LaunchpadProvider
from .notabug import NotABugProvider
from .sourcehut import SourceHutProvider


@dataclass(frozen=True)
class ProviderSpec:
    """Declarative description of one built-in provider."""

    name: str  # --validate choice / JSON + CSV key
    # Typed as Any (mirroring CUSTOM_PROVIDER_TYPES): the concrete classes
    # share only the abstract BaseGitProvider, whose __init__ signature
    # (config, ...) differs from every concrete constructor.
    cls: Any
    host: str  # canonical SSH hostname (documentation; class owns its config)
    login_user: str = "git"  # SSH login account (documentation)
    default: bool = False  # member of the default six (--validate default)
    username_extraction: bool = False  # banner reveals the account name
    # Sourced from the provider class single-source rule and kept honest by
    # tests/test_providers.py::TestOrgDiscoveryCapabilities (mirrors the
    # class attributes; update both together).
    # "api" | "heuristic" | "token-required" | "none"
    org_discovery: str = "none"


PROVIDER_SPECS: List[ProviderSpec] = [
    ProviderSpec(
        "github",
        GitHubProvider,
        "github.com",
        default=True,
        username_extraction=True,
        org_discovery="api",
    ),
    ProviderSpec(
        "gitlab", GitLabProvider, "gitlab.com", default=True, username_extraction=True
    ),
    ProviderSpec("bitbucket", BitbucketProvider, "bitbucket.org", default=True),
    ProviderSpec(
        "codeberg",
        CodebergProvider,
        "codeberg.org",
        default=True,
        username_extraction=True,
        org_discovery="token-required",
    ),
    ProviderSpec(
        "gitea",
        GiteaProvider,
        "gitea.com",
        default=True,
        username_extraction=True,
        org_discovery="token-required",
    ),
    ProviderSpec(
        "huggingface",
        HuggingFaceProvider,
        "hf.co",
        default=True,
        username_extraction=True,
        org_discovery="heuristic",
    ),
    ProviderSpec("dataops", DataOpsProvider, "app.dataops.live"),
    ProviderSpec(
        "assembla",
        AssemblaProvider,
        "git.assembla.com",
        username_extraction=True,
    ),
    ProviderSpec("boltic", BolticProvider, "ssh.git.boltic.io"),
    ProviderSpec("sourcehut", SourceHutProvider, "git.sr.ht", username_extraction=True),
    ProviderSpec("notabug", NotABugProvider, "notabug.org", username_extraction=True),
    ProviderSpec("azuredevops", AzureDevOpsProvider, "ssh.dev.azure.com"),
    ProviderSpec(
        "framagit", FramagitProvider, "framagit.org", username_extraction=True
    ),
    ProviderSpec("gitverse", GitVerseProvider, "gitverse.ru"),
    ProviderSpec("launchpad", LaunchpadProvider, "git.launchpad.net"),
    ProviderSpec(
        "gitee",
        GiteeProvider,
        "gitee.com",
        username_extraction=True,
        org_discovery="token-required",
    ),
    ProviderSpec("coding", CodingProvider, "e.coding.net"),
    ProviderSpec(
        "codeup", CodeupProvider, "codeup.aliyun.com", username_extraction=True
    ),
    ProviderSpec("gitflic", GitFlicProvider, "gitflic.ru"),
]

# Display order == registry order (README table, `--validate all` expansion).
PROVIDER_NAMES: List[str] = [spec.name for spec in PROVIDER_SPECS]

DEFAULT_PROVIDER_NAMES: List[str] = [
    spec.name for spec in PROVIDER_SPECS if spec.default
]


def provider_classes() -> Dict[str, Any]:
    """Name -> provider class mapping for ServerValidator."""
    return {spec.name: spec.cls for spec in PROVIDER_SPECS}
