"""
Key-format tests for FIDO2/sk hardware keys (PLAN 8.1) and PuTTY PPK
files (PLAN 8.2).

All fixtures are synthetic: sk containers and PPK files are constructed
by hand from the documented wire formats — no hardware token, no real
key material, no network.
"""

import base64
import struct

import pytest

from keychecker.core.key_analyzer import SSHKeyAnalyzer


def sshstr(data: bytes) -> bytes:
    """SSH wire-format string: uint32 big-endian length + bytes."""
    return struct.pack(">I", len(data)) + data


def build_sk_pem(
    key_type: bytes,
    application: bytes,
    material_fields,
    cipher: str = "none",
) -> str:
    """Build a synthetic OpenSSH container wrapping an sk public blob.

    Blob field order follows PROTOCOL.u2f / ssh-sk.c serialize_public:
    keytype → key material → application (application LAST — verified
    against `ssh-keygen -lf` during review).
    """
    pub_blob = sshstr(key_type) + b"".join(material_fields) + sshstr(application)
    container = (
        b"openssh-key-v1\x00"
        + sshstr(cipher.encode())
        + sshstr(b"none")
        + sshstr(b"")
        + struct.pack(">I", 1)
        + sshstr(pub_blob)
        + sshstr(b"")  # private section placeholder
    )
    b64 = base64.b64encode(container).decode()
    lines = "\n".join(b64[i : i + 70] for i in range(0, len(b64), 70))
    return (
        f"-----BEGIN OPENSSH PRIVATE KEY-----\n{lines}\n"
        f"-----END OPENSSH PRIVATE KEY-----\n"
    )


def build_ppk(version: str, encryption: str, blob: bytes, comment: str) -> str:
    """Build a synthetic PuTTY PPK v2/v3 file."""
    b64 = base64.b64encode(blob).decode()
    lines = [b64[i : i + 15] for i in range(0, len(b64), 15)]
    body = [
        f"PuTTY-User-Key-File-{version}: Ed25519",
        f"Encryption: {encryption}",
        f"Comment: {comment}",
        f"Public-Lines: {len(lines)}",
    ] + lines
    body += ["Private-Lines: 1", "AAAA", "Private-MAC: deadbeef"]
    return "\n".join(body) + "\n"


ED25519_SK_TYPE = b"sk-ssh-ed25519@openssh.com"
ECDSA_SK_TYPE = b"sk-ecdsa-sha2-nistp256@openssh.com"


@pytest.fixture
def analyzer():
    return SSHKeyAnalyzer()


class TestFido2SkKeys:
    """PLAN 8.1: hardware-backed keys analyzed structurally."""

    def test_ed25519_sk_analysis(self, analyzer, tmp_path):
        pem = build_sk_pem(
            ED25519_SK_TYPE,
            b"openssh.com",
            [sshstr(b"\x01" * 32)],  # 32-byte public
        )
        key_file = tmp_path / "id_ed25519_sk"
        key_file.write_text(pem)
        result = analyzer.analyze_key_file(str(key_file))

        assert result["key"]["type"] == "ed25519-sk"
        assert result["key"]["bits"] == 256
        assert result["key"]["passphrase"] is False
        assert result["key"]["hardware_backed"] is True
        assert result["key"]["application"] == "openssh.com"
        assert result["security"]["hardware_backed"] is True
        assert result["security"]["deprecated"] is False
        # public key line + fingerprint from the container's public blob
        assert result["public_key"]["key_string"].startswith(
            "sk-ssh-ed25519@openssh.com "
        )
        assert result["public_key"]["fingerprint_sha256"].startswith("SHA256:")
        assert result["public_key"]["fingerprint_md5"].startswith("MD5:")
        assert any("FIDO2" in w for w in result["warnings"])

    def test_ecdsa_sk_analysis(self, analyzer, tmp_path):
        pem = build_sk_pem(
            ECDSA_SK_TYPE,
            b"my-app",
            [sshstr(b"nistp256"), sshstr(b"\x04" + b"\x02" * 64)],
        )
        key_file = tmp_path / "id_ecdsa_sk"
        key_file.write_text(pem)
        result = analyzer.analyze_key_file(str(key_file))

        assert result["key"]["type"] == "ecdsa-sk"
        assert result["key"]["bits"] == 256
        assert result["key"]["curve"] == "nistp256"
        assert result["key"]["application"] == "my-app"

    def test_encrypted_sk_container_passphrase_flag(self, analyzer, tmp_path):
        pem = build_sk_pem(
            ED25519_SK_TYPE,
            b"openssh.com",
            [sshstr(b"\x01" * 32)],
            cipher="aes256-ctr",
        )
        key_file = tmp_path / "id_sk_enc"
        key_file.write_text(pem)
        result = analyzer.analyze_key_file(str(key_file))
        assert result["key"]["passphrase"] is True

    def test_fingerprints_differ_between_keys(self, analyzer, tmp_path):
        key_a = tmp_path / "a"
        key_a.write_text(build_sk_pem(ED25519_SK_TYPE, b"app", [sshstr(b"\x01" * 32)]))
        key_b = tmp_path / "b"
        key_b.write_text(build_sk_pem(ED25519_SK_TYPE, b"app", [sshstr(b"\x02" * 32)]))
        ra = analyzer.analyze_key_file(str(key_a))
        rb = analyzer.analyze_key_file(str(key_b))
        assert (
            ra["public_key"]["fingerprint_sha256"]
            != rb["public_key"]["fingerprint_sha256"]
        )

    def test_validation_not_blocked_by_analysis(self, analyzer, tmp_path):
        """The structural result lets run_analysis proceed to validation."""
        pem = build_sk_pem(ED25519_SK_TYPE, b"openssh.com", [sshstr(b"\x01" * 32)])
        key_file = tmp_path / "sk"
        key_file.write_text(pem)
        result = analyzer.analyze_key_file(str(key_file))
        assert "validation_skipped" not in result  # unlike PPK (8.2)


class TestPuttyPpk:
    """PLAN 8.2: PPK v2/v3 structural analysis, validation skipped."""

    def _blob(self):
        return sshstr(b"ssh-ed25519") + sshstr(b"\x07" * 32)

    def test_ppk_v3_analysis(self, analyzer, tmp_path):
        f = tmp_path / "key.ppk"
        f.write_text(build_ppk("3", "none", self._blob(), "test-key"))
        result = analyzer.analyze_key_file(str(f))

        assert result["key"]["type"] == "ed25519"
        assert result["key"]["format"] == "putty-ppk-v3"
        assert result["key"]["passphrase"] is False
        assert result["public_key"]["comment"] == "test-key"
        assert result["public_key"]["fingerprint_sha256"].startswith("SHA256:")
        assert result["validation_skipped"]
        assert "OpenSSH/PEM" in result["validation_skipped"]
        assert any("puttygen" in w for w in result["warnings"])

    def test_ppk_encrypted_flag(self, analyzer, tmp_path):
        f = tmp_path / "key.ppk"
        f.write_text(build_ppk("2", "aes256-cbc", self._blob(), "enc"))
        result = analyzer.analyze_key_file(str(f))
        assert result["key"]["format"] == "putty-ppk-v2"
        assert result["key"]["passphrase"] is True
        assert result["security"]["encrypted"] is True

    def test_rsa_ppk_type_mapping(self, analyzer, tmp_path):
        blob = sshstr(b"ssh-rsa") + sshstr(b"\x01" * 128)
        f = tmp_path / "rsa.ppk"
        f.write_text(build_ppk("3", "none", blob, "rsa-key"))
        result = analyzer.analyze_key_file(str(f))
        assert result["key"]["type"] == "rsa"

    def test_garbage_ppk_raises_clean_error(self, analyzer, tmp_path):
        f = tmp_path / "bad.ppk"
        f.write_text("PuTTY-User-Key-File-3: Ed25519\nno-body\n")
        with pytest.raises(ValueError, match="PuTTY PPK structure unrecognized"):
            analyzer.analyze_key_file(str(f))


class TestPpkJsonE2E:
    """validation_skipped reaches the JSON document (PLAN 8.2 + review)."""

    def test_ppk_json_carries_skip_reason(self, tmp_path, monkeypatch):
        import json as json_mod

        from keychecker import cli

        f = tmp_path / "key.ppk"
        f.write_text(build_ppk("3", "none", self._blob(), "test-key"))
        out = tmp_path / "summary.json"
        monkeypatch.setattr(
            "sys.argv",
            [
                "keychecker",
                str(f),
                "--no-validate",
                "--json",
                str(out),
                "--no-banner",
            ],
        )
        assert cli.main() == 0
        doc = json_mod.loads(out.read_text())
        assert doc["validation"] is None  # skipped
        assert "OpenSSH/PEM" in doc["validation_skipped"]
        assert any("puttygen" in w for w in doc["warnings"])

    def _blob(self):
        return sshstr(b"ssh-ed25519") + sshstr(b"\x07" * 32)
