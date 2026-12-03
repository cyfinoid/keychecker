"""
Shared test fixtures.

The suite is hermetic: private-key fixtures are generated in-test. The old
``test_keys/`` directory was gitignored and absent on fresh clones, which
broke ``tests/test_cli.py``, ``tests/test_json_output.py`` and
``tests/test_custom_server.py`` for any new contributor.
"""

import stat

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ed25519


@pytest.fixture(scope="session")
def ed25519_key_file(tmp_path_factory):
    """Path to a real, valid, unencrypted OpenSSH private key, generated
    once per test session and written with mode 0600 (like a real key).

    Returns the path as a ``str`` because the CLI and JSON documents treat
    it as the user-supplied ``input`` value.
    """
    key = ed25519.Ed25519PrivateKey.generate()
    pem = key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.OpenSSH,
        encryption_algorithm=serialization.NoEncryption(),
    )
    path = tmp_path_factory.mktemp("keys") / "id_ed25519_test"
    path.write_bytes(pem)
    path.chmod(stat.S_IRUSR | stat.S_IWUSR)
    return str(path)
