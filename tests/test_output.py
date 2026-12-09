"""
OutputFormatter unit tests for the human-readable formatting paths.

Complements the existing build_csv_row / org-discovery coverage; PLAN 3.2.
"""

from keychecker.utils.output import OutputFormatter


def _formatter(**kwargs):
    return OutputFormatter(**kwargs)


def _analysis_result():
    """Minimal analyze_key_file-shaped dict (happy path)."""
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


class TestKeyAnalysisFormatting:
    def test_contains_key_metadata(self):
        out = _formatter().format_key_analysis(_analysis_result())
        assert "ed25519" in out
        assert "SHA256:abc123" in out
        assert "user@host" in out

    def test_no_banner_mode_still_formats_analysis(self):
        out = _formatter(no_banner=True).format_key_analysis(_analysis_result())
        assert "ed25519" in out

    def test_banner_suppressed_when_no_banner(self, capsys):
        _formatter(no_banner=True).print_banner()
        assert capsys.readouterr().out == ""

    def test_banner_printed_by_default(self, capsys):
        _formatter().print_banner()
        assert "KeyChecker" in capsys.readouterr().out

    def test_passphrase_protected_key_is_flagged(self):
        result = _analysis_result()
        result["key"]["passphrase"] = True
        out = _formatter().format_key_analysis(result)
        assert "passphrase" in out.lower()

    def test_deprecation_warnings_are_reported(self):
        result = _analysis_result()
        result["warnings"] = ["DSA is deprecated"]
        out = _formatter().format_key_analysis(result)
        assert "DSA is deprecated" in out


class TestSingleValidationFormatting:
    def test_authenticated_with_username(self):
        out = _formatter().format_single_validation_result(
            "github",
            {
                "reachable": True,
                "authenticated": True,
                "username": "john_doe",
                "error": None,
            },
        )
        assert "github" in out
        assert "john_doe" in out
        assert "✅" in out

    def test_authenticated_without_username(self):
        out = _formatter().format_single_validation_result(
            "bitbucket",
            {"reachable": True, "authenticated": True, "username": None},
        )
        assert "bitbucket" in out
        assert "authenticated ✅" in out

    def test_auth_failure_shows_error(self):
        out = _formatter().format_single_validation_result(
            "gitlab",
            {
                "reachable": True,
                "authenticated": False,
                "error": "Authentication failed - key not authorized",
            },
        )
        # The single-result formatter renders a generic failure line; the
        # detailed error goes into the result dict, not the banner line.
        assert "gitlab" in out
        assert "❌" in out
        assert "Authentication failed" in out

    def test_unreachable_shows_connection_failure(self):
        out = _formatter().format_single_validation_result(
            "gitea",
            {
                "reachable": False,
                "authenticated": False,
                "error": "Connection failed - ssh:",
            },
        )
        assert "❌" in out


class TestValidationResultsFormatting:
    def test_multiple_servers_all_listed(self):
        out = _formatter().format_validation_results(
            {
                "github": {
                    "reachable": True,
                    "authenticated": True,
                    "username": "alice",
                },
                "gitea": {
                    "reachable": False,
                    "authenticated": False,
                    "error": "Connection failed - ssh:",
                },
            }
        )
        assert "github" in out and "alice" in out
        assert "gitea" in out and "❌" in out

    def test_empty_results_render_without_crash(self):
        out = _formatter().format_validation_results({})
        assert isinstance(out, str)


class TestRepoDiscoveryFormatting:
    def test_accessible_repos_grouped_by_owner(self):
        out = _formatter().format_repository_discovery_results(
            {
                "accessible_repositories": [
                    {
                        "owner": "acme",
                        "repository": "acme/secret",
                        "full_name": "acme/secret",
                        "type": "organization",
                    },
                    {
                        "owner": "acme",
                        "repository": "acme/api",
                        "full_name": "acme/api",
                        "type": "organization",
                    },
                ],
                "total_attempts": 42,
                "successful_attempts": 2,
                "failed_attempts": 40,
            }
        )
        assert "acme/secret" in out
        assert "acme/api" in out
        assert "Organization" in out

    def test_no_repos_found_message(self):
        out = _formatter().format_repository_discovery_results(
            {
                "accessible_repositories": [],
                "total_attempts": 10,
                "successful_attempts": 0,
                "failed_attempts": 10,
            }
        )
        assert isinstance(out, str)
        assert out.strip() != ""


class TestCompleteAnalysisFormatting:
    def test_analysis_plus_validation_and_discovery(self):
        out = _formatter().format_analysis_result(
            _analysis_result(),
            validation_results={
                "github": {
                    "reachable": True,
                    "authenticated": True,
                    "username": "alice",
                }
            },
            repo_discovery_results={
                "accessible_repositories": [
                    {
                        "owner": "acme",
                        "repository": "acme/secret",
                        "full_name": "acme/secret",
                        "type": "organization",
                    }
                ],
                "total_attempts": 1,
                "successful_attempts": 1,
                "failed_attempts": 0,
            },
        )
        assert "ed25519" in out
        assert "alice" in out
        assert "acme/secret" in out

    def test_analysis_only(self):
        out = _formatter().format_analysis_result(_analysis_result())
        assert "ed25519" in out
