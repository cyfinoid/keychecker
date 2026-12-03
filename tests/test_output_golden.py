"""
Output-equality harness (PLAN 4.5) — the behavior-preservation gate for the
Phase 4 architecture refactor.

Every expected string below was captured byte-for-byte from the
pre-refactor implementation. The Phase 4 template-method / registry /
URL-helper refactor must keep these EXACT — any diff here is a behavior
change, not a test to update. (If a behavior change is ever intended, the
maintainer updates the golden explicitly in the same commit.)
"""

import pytest

from keychecker.plugins.base import (
    ServerConfig,
    build_repo_url,
    custom_server_display_name,
)
from keychecker.utils.output import OutputFormatter


def _formatter():
    return OutputFormatter(no_banner=True, verbose=False)


def _analysis():
    return {
        "input": "/keys/id_ed25519",
        "key": {
            "type": "ed25519",
            "bits": 256,
            "passphrase": False,
            "comment": "user@host",
        },
        "public_key": {
            "key_string": "ssh-ed25519 AAAA user@host",
            "fingerprint_sha256": "SHA256:abc123",
            "fingerprint_md5": "MD5:12:34",
            "comment": "user@host",
        },
        "security": {"deprecated": False, "insecure": False},
        "insights": {"local_user": "user", "host": "host"},
        "warnings": [],
    }


def _validations():
    return {
        "github": {
            "reachable": True,
            "authenticated": True,
            "username": "alice",
            "banner": "Hi alice!",
            "error": None,
        },
        "bitbucket": {
            "reachable": True,
            "authenticated": True,
            "username": None,
            "banner": "authenticated via ssh key.",
            "error": None,
        },
        "gitlab": {
            "reachable": True,
            "authenticated": False,
            "username": None,
            "banner": "Permission denied (publickey).",
            "error": "Authentication failed - key not authorized",
        },
        "gitea": {
            "reachable": False,
            "authenticated": False,
            "username": None,
            "banner": "ssh: connect to host x port 22: Connection refused",
            "error": "Connection failed - ssh:",
        },
        "huggingface": {
            "reachable": True,
            "authenticated": False,
            "username": None,
            "banner": "weird",
            "error": None,
        },
    }


def _org_discovery():
    return {
        "server": "github",
        "username": "alice",
        "organizations": ["acme"],
        "manual_organizations": ["acme"],
        "discovery_method": "manual",
        "api_available": True,
        "api_token_provided": False,
        "error": None,
    }


def _repos():
    return {
        "accessible_repositories": [
            {
                "owner": "alice",
                "repository": "alice/secret",
                "full_name": "alice/secret",
                "url": "git@github.com:alice/secret.git",
                "type": "user",
            },
            {
                "owner": "acme",
                "repository": "acme/api",
                "full_name": "acme/api",
                "url": "git@github.com:acme/api.git",
                "type": "organization",
            },
        ],
        "total_attempts": 30,
        "successful_attempts": 2,
        "failed_attempts": 28,
    }


class TestGoldenKeyAnalysis:
    def test_format_key_analysis(self):
        assert _formatter().format_key_analysis(_analysis()) == (
            "Key: /keys/id_ed25519\n"
            "Type: ed25519\n"
            "Bits: 256\n"
            "Passphrase: NO\n"
            "Public: ssh-ed25519 AAAA user@host\n"
            "Comment: user@host\n"
            "SHA256: SHA256:abc123\n"
            "MD5: MD5:12:34\n"
            "Insights: local_user=user, host=host"
        )


class TestGoldenSingleValidation:
    @pytest.mark.parametrize(
        "server,expected",
        [
            ("github", "- github: alice ✅"),
            ("bitbucket", "- bitbucket: authenticated ✅"),
            ("gitlab", "- gitlab: ❌ Authentication failed"),
            ("gitea", "- gitea: ❌ Connection failed"),
            ("huggingface", "- huggingface: ❌ Authentication failed"),
        ],
    )
    def test_single_lines(self, server, expected):
        result = _validations()[server]
        assert _formatter().format_single_validation_result(server, result) == expected


class TestGoldenMultiValidation:
    def test_format_validation_results(self):
        assert _formatter().format_validation_results(_validations()) == (
            "- github: alice ✅\n"
            "- bitbucket: authenticated ✅\n"
            "- gitlab: ❌ Authentication failed - key not authorized\n"
            "- gitea: ❌ Connection failed - ssh:\n"
            "- huggingface: ❌ None"
        )


class TestGoldenOrgDiscovery:
    def test_format_organization_discovery(self):
        assert _formatter().format_organization_discovery(_org_discovery()) == (
            "\n"
            "Organization Discovery:\n"
            "Identified user: alice\n"
            "User-supplied organizations: acme\n"
            "Found organizations: acme\n"
            "Total organizations: 1\n"
            "Discovery method: user-supplied orgs (API discovery off)"
        )


class TestGoldenRepoDiscovery:
    def test_format_repository_discovery_results(self):
        assert _formatter().format_repository_discovery_results(_repos()) == (
            "\n"
            "Repository Discovery Results:\n"
            "Total attempts: 30\n"
            "Accessible repositories: 2\n"
            "Failed attempts: 28\n"
            "\n"
            "👤 User: alice\n"
            "  📁 alice/secret\n"
            "\n"
            "🏢 Organization: acme\n"
            "  📁 acme/api"
        )


class TestGoldenFullAnalysis:
    def test_format_analysis_result_combo(self):
        assert _formatter().format_analysis_result(
            _analysis(), _validations(), _repos()
        ) == (
            "Key: /keys/id_ed25519\n"
            "Type: ed25519\n"
            "Bits: 256\n"
            "Passphrase: NO\n"
            "Public: ssh-ed25519 AAAA user@host\n"
            "Comment: user@host\n"
            "SHA256: SHA256:abc123\n"
            "MD5: MD5:12:34\n"
            "Insights: local_user=user, host=host\n"
            "\n"
            "Validation:\n"
            "- github: alice ✅\n"
            "- bitbucket: authenticated ✅\n"
            "- gitlab: ❌ Authentication failed - key not authorized\n"
            "- gitea: ❌ Connection failed - ssh:\n"
            "- huggingface: ❌ None\n"
            "\n"
            "Repository Discovery Results:\n"
            "Organizations: none found\n"
            "Targets for repository testing: None only\n"
            "Total attempts: 30\n"
            "Accessible repositories: 2\n"
            "Failed attempts: 28\n"
            "Found repositories:\n"
            "  👤 alice/secret (user)\n"
            "  🏢 acme/api (organization)"
        )


class TestGoldenCsvAndUrls:
    def test_build_csv_row(self):
        assert OutputFormatter().build_csv_row(
            "/keys/id_ed25519", "SHA256:abc123", _validations()
        ) == ["/keys/id_ed25519", "SHA256:abc123", "github:alice"]

    def test_build_repo_url_shapes(self):
        cfg22 = ServerConfig(name="x", hostname="h.com", port=22, username="git")
        cfg2222 = ServerConfig(name="x", hostname="h.com", port=2222, username="code")
        assert build_repo_url(cfg22, "acme", "proj") == "git@h.com:acme/proj.git"
        assert (
            build_repo_url(cfg2222, "acme", "proj")
            == "ssh://code@h.com:2222/acme/proj.git"
        )

    def test_custom_server_display_name(self):
        assert custom_server_display_name("generic", "h.com", 22) == "generic-h.com"
        assert (
            custom_server_display_name("gitlab", "h.com", 2222) == "gitlab-h.com:2222"
        )
