"""
Batch/directory mode tests (PLAN 8.3): per-key runs, combined JSON,
exit-code aggregation, per-key error isolation. All hermetic (--no-validate).
"""

import csv
import json
import shutil

import pytest

from keychecker import cli


@pytest.fixture
def batch_dir(tmp_path, ed25519_key_file):
    """Directory with two valid keys, one broken file, one skipped .pub."""
    d = tmp_path / "keys"
    d.mkdir()
    shutil.copy(ed25519_key_file, d / "id_a")
    shutil.copy(ed25519_key_file, d / "id_b")
    (d / "broken").write_text("not a key at all\n")
    (d / "id_a.pub").write_text("ssh-ed25519 AAAA skipme\n")
    return d


def _run(argv, monkeypatch):
    monkeypatch.setattr("sys.argv", ["keychecker"] + argv)
    try:
        return cli.main()
    except SystemExit as e:  # validate_args exits directly
        return e.code if isinstance(e.code, int) else 1


class TestBatchMode:
    def test_batch_processes_keys_and_aggregates(
        self, batch_dir, monkeypatch, tmp_path
    ):
        out = tmp_path / "batch.json"
        exit_code = _run(
            [
                str(batch_dir),
                "--no-validate",
                "--json",
                str(out),
                "--no-banner",
            ],
            monkeypatch,
        )
        # broken file -> exit 1 (highest severity present)
        assert exit_code == 1

        doc = json.loads(out.read_text())
        assert doc["batch"] is True
        assert doc["schema_version"] == 1
        assert doc["summary"]["total"] == 3  # .pub excluded, broken included
        assert doc["summary"]["exit_codes"] == {"0": 2, "1": 1}

        files = {r["file"] for r in doc["results"]}
        assert files == {"id_a", "id_b", "broken"}

        by_file = {r["file"]: r for r in doc["results"]}
        assert by_file["id_a"]["exit_code"] == 0
        assert by_file["id_a"]["result"]["key"]["type"] == "ed25519"
        assert by_file["broken"]["exit_code"] == 1
        assert "error" in by_file["broken"]["result"]

    def test_batch_all_valid_exits_zero(self, tmp_path, monkeypatch, ed25519_key_file):
        d = tmp_path / "keys"
        d.mkdir()
        shutil.copy(ed25519_key_file, d / "k1")
        shutil.copy(ed25519_key_file, d / "k2")
        out = tmp_path / "batch.json"
        exit_code = _run(
            [str(d), "--no-validate", "--json", str(out), "--no-banner"],
            monkeypatch,
        )
        assert exit_code == 0
        doc = json.loads(out.read_text())
        assert doc["summary"]["exit_codes"] == {"0": 2}

    def test_empty_directory_exits_one(self, tmp_path, monkeypatch):
        d = tmp_path / "empty"
        d.mkdir()
        exit_code = _run([str(d), "--no-validate", "--no-banner"], monkeypatch)
        assert exit_code == 1

    def test_csv_appends_row_per_key(self, batch_dir, monkeypatch, tmp_path):
        csv_out = tmp_path / "results.csv"
        exit_code = _run(
            [
                str(batch_dir),
                "--no-validate",
                "--csv",
                str(csv_out),
                "--no-banner",
            ],
            monkeypatch,
        )
        assert exit_code == 1
        rows = list(csv.reader(open(csv_out, newline="")))
        # two keys parsed successfully; broken key produces no row
        assert len(rows) == 2
        assert rows[0][2] == "N"  # no validation -> N

    def test_discovery_flags_rejected_with_directory(self, batch_dir, monkeypatch):
        exit_code = _run(
            [
                str(batch_dir),
                "--no-validate",
                "--smart-wordlist",
                "--no-banner",
            ],
            monkeypatch,
        )
        assert exit_code == 1

    def test_batch_schema_version(self, batch_dir, monkeypatch, tmp_path):
        out = tmp_path / "batch.json"
        _run(
            [str(batch_dir), "--no-validate", "--json", str(out), "--no-banner"],
            monkeypatch,
        )
        doc = json.loads(out.read_text())
        assert doc["schema_version"] == 1
