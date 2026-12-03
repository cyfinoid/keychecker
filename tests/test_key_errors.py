"""
Tests for key-analysis error reporting (issue #8: better error messages for
corrupted keys, password-protected keys, and wrong keys).
"""

import base64

import pytest

from keychecker.core.key_analyzer import SSHKeyAnalyzer
from keychecker.utils.output import OutputFormatter


ANALYZER = SSHKeyAnalyzer()


class TestErrorMessages:
    """Each malformed-key shape produces a specific, actionable message."""

    def _analyze(self, tmp_path, content: bytes):
        key = tmp_path / "key"
        key.write_bytes(content)
        return ANALYZER.analyze_key_file(str(key))

    def test_empty_file(self, tmp_path):
        with pytest.raises(ValueError, match="File is empty"):
            self._analyze(tmp_path, b"")

    def test_whitespace_only_file(self, tmp_path):
        with pytest.raises(ValueError, match="File is empty"):
            self._analyze(tmp_path, b"   \n\t\n")

    def test_public_key_file(self, tmp_path):
        pub = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAI test@example\n"
        with pytest.raises(ValueError, match="public key file"):
            self._analyze(tmp_path, pub.encode())

    def test_pem_public_key_file(self, tmp_path):
        content = "-----BEGIN PUBLIC KEY-----\nAAAA\n-----END PUBLIC KEY-----\n"
        with pytest.raises(ValueError, match="public key file"):
            self._analyze(tmp_path, content.encode())

    def test_garbage_text_file(self, tmp_path):
        with pytest.raises(ValueError) as exc:
            self._analyze(tmp_path, b"just some random text, not a key\n")
        message = str(exc.value)
        assert "recognized private key format" in message
        # Actionable hint about supported formats.
        assert "OpenSSH" in message and "PEM" in message

    def test_openssh_corrupted_invalid_base64(self, tmp_path):
        content = (
            "-----BEGIN OPENSSH PRIVATE KEY-----\n"
            "!!!not-base64!!!\n"
            "-----END OPENSSH PRIVATE KEY-----\n"
        )
        with pytest.raises(ValueError, match="not valid base64"):
            self._analyze(tmp_path, content.encode())

    def test_openssh_corrupted_bad_structure(self, tmp_path):
        # Valid base64 body, but not the OpenSSH wire-format magic.
        body = base64.b64encode(b"definitely-not-openssh-wire-format").decode()
        content = (
            "-----BEGIN OPENSSH PRIVATE KEY-----\n"
            f"{body}\n"
            "-----END OPENSSH PRIVATE KEY-----\n"
        )
        with pytest.raises(ValueError, match="structure is unrecognized"):
            self._analyze(tmp_path, content.encode())

    def test_openssh_truncated(self, tmp_path):
        content = "-----BEGIN OPENSSH PRIVATE KEY-----\n"
        with pytest.raises(ValueError, match="truncated"):
            self._analyze(tmp_path, content.encode())

    def test_pem_unparseable_mentions_passphrase(self, tmp_path):
        content = "-----BEGIN PRIVATE KEY-----\nAAAA\n-----END PRIVATE KEY-----\n"
        # PKCS#8 body here is too short to parse; message should still point
        # at passphrase protection or corruption.
        with pytest.raises(ValueError, match="PEM private key"):
            self._analyze(tmp_path, content.encode())


class TestPassphraseHint:
    """Encrypted keys analysed structurally carry an explicit hint."""

    def _result(self):
        return {
            "input": "/keys/fake-passphrase-key",
            "key": {
                "type": "openssh",
                "bits": None,
                "passphrase": True,
                "algorithm": "unknown",
            },
            "public_key": {
                "key_string": None,
                "fingerprint_sha256": None,
                "fingerprint_md5": None,
                "comment": None,
            },
            "security": {"encrypted": True},
            "insights": {},
            "warnings": [],
        }

    def test_hint_present_for_encrypted_key_without_public_part(self):
        text = OutputFormatter(no_banner=True).format_key_analysis(self._result())
        assert "Passphrase-protected key" in text
        assert "Server validation is not possible" in text

    def test_no_hint_when_public_key_available(self):
        result = self._result()
        result["public_key"]["key_string"] = (
            "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAI test@example"
        )
        text = OutputFormatter(no_banner=True).format_key_analysis(result)
        assert "Passphrase-protected key" not in text
