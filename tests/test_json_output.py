"""
Tests for the --json machine-readable output flag (issue #6).
"""

import json

import pytest

from keychecker import __version__
from keychecker.cli import _write_json_output, create_parser


class TestJsonArgParsing:
    """--json accepts a path or '-' for stdout."""

    def test_json_flag_with_path(self):
        parser = create_parser()
        args = parser.parse_args(["key", "--json", "out.json"])
        assert args.json == "out.json"

    def test_json_flag_with_stdout_marker(self):
        parser = create_parser()
        args = parser.parse_args(["key", "--json", "-"])
        assert args.json == "-"


class TestWriteJsonOutput:
    """The writer emits sorted, indented JSON to a file or stdout."""

    def test_write_to_file(self, tmp_path):
        target = tmp_path / "summary.json"
        _write_json_output(str(target), {"b": 1, "a": [1, 2]})

        text = target.read_text()
        assert text.endswith("\n")
        assert json.loads(text) == {"b": 1, "a": [1, 2]}
        # Sorted keys for stable diffs.
        assert text.index('"a"') < text.index('"b"')

    def test_write_to_stdout(self, capsys):
        _write_json_output("-", {"ok": True})
        captured = capsys.readouterr()
        assert json.loads(captured.out) == {"ok": True}


class TestJsonEndToEnd:
    """Full CLI run with --json produces the expected document shape."""

    def _run(self, tmp_path, monkeypatch, json_arg, key_path):
        from keychecker import cli

        out = tmp_path / "summary.json"
        monkeypatch.setattr(
            "sys.argv",
            [
                "keychecker",
                key_path,
                "--no-validate",
                "--json",
                json_arg,
                "--no-banner",
            ],
        )
        exit_code = cli.main()
        return exit_code, out

    def test_json_file_written_on_success(
        self, tmp_path, monkeypatch, ed25519_key_file
    ):
        out = tmp_path / "summary.json"
        exit_code, _ = self._run(tmp_path, monkeypatch, str(out), ed25519_key_file)
        assert exit_code == 0

        doc = json.loads(out.read_text())
        assert doc["keychecker_version"] == __version__
        assert doc["schema_version"] == 1  # PLAN 5.5: versioned JSON contract
        assert doc["input"] == ed25519_key_file
        assert doc["key"]["type"] == "ed25519"
        assert doc["key"]["passphrase"] is False
        assert doc["public_key"]["fingerprint_sha256"].startswith("SHA256:")
        assert doc["security"]["deprecated"] is False
        # Nothing was validated or discovered in this run.
        assert doc["validation"] is None
        assert doc["organization_discovery"] is None
        assert doc["repository_discovery"] is None

    def test_json_stdout_is_pure_json(
        self, tmp_path, monkeypatch, capsys, ed25519_key_file
    ):
        from keychecker import cli

        monkeypatch.setattr(
            "sys.argv",
            [
                "keychecker",
                ed25519_key_file,
                "--no-validate",
                "--json",
                "-",
                "--no-banner",
            ],
        )
        exit_code = cli.main()
        assert exit_code == 0

        captured = capsys.readouterr()
        # stdout must parse as a single JSON document (no banner, no human
        # output mixed in).
        doc = json.loads(captured.out)
        assert doc["key"]["type"] == "ed25519"
        assert "KeyChecker" not in captured.out

    def test_json_not_written_when_key_invalid(self, tmp_path, monkeypatch):
        from keychecker import cli

        bad_key = tmp_path / "bad.key"
        bad_key.write_text("not a key at all\n")
        out = tmp_path / "summary.json"

        monkeypatch.setattr(
            "sys.argv",
            [
                "keychecker",
                str(bad_key),
                "--no-validate",
                "--json",
                str(out),
                "--no-banner",
            ],
        )
        # print_error exits the process directly on this path.
        with pytest.raises(SystemExit) as exc:
            cli.main()
        assert exc.value.code == 1
        assert not out.exists()
