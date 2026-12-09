"""
Git hosting provider plugins for KeyChecker.
"""

from .base import BaseGitProvider
from .github import GitHubProvider, GitHubEnterpriseProvider
from .gitlab import GitLabProvider, GitLabSelfHostedProvider
from .bitbucket import BitbucketProvider, BitbucketSelfHostedProvider
from .codeberg import CodebergProvider
from .gitea import GiteaProvider, GiteaSelfHostedProvider
from .generic import GenericSSHProvider
from .huggingface import HuggingFaceProvider
from .assembla import AssemblaProvider
from .azuredevops import AzureDevOpsProvider, AzureDevOpsSelfHostedProvider
from .boltic import BolticProvider
from .dataops import DataOpsProvider
from .framagit import FramagitProvider
from .gitverse import GitVerseProvider
from .launchpad import LaunchpadProvider
from .notabug import NotABugProvider
from .sourcehut import SourceHutProvider
from .coding import CodingProvider
from .codeup import CodeupProvider
from .gitee import GiteeProvider
from .gitflic import GitFlicProvider

__all__ = [
    "BaseGitProvider",
    "GitHubProvider",
    "GitHubEnterpriseProvider",
    "GitLabProvider",
    "GitLabSelfHostedProvider",
    "BitbucketProvider",
    "BitbucketSelfHostedProvider",
    "CodebergProvider",
    "GiteaProvider",
    "GiteaSelfHostedProvider",
    "GenericSSHProvider",
    "HuggingFaceProvider",
    "AssemblaProvider",
    "AzureDevOpsProvider",
    "AzureDevOpsSelfHostedProvider",
    "BolticProvider",
    "DataOpsProvider",
    "FramagitProvider",
    "GitVerseProvider",
    "LaunchpadProvider",
    "NotABugProvider",
    "SourceHutProvider",
    "CodingProvider",
    "CodeupProvider",
    "GiteeProvider",
    "GitFlicProvider",
]
