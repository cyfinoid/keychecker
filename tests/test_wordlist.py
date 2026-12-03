"""
Wordlist resolution tests (PLAN 6.3/6.7): bundled seed list, --smart-wordlist
candidate generation, and merge/dedupe semantics.
"""

from pathlib import Path

import pytest

from keychecker.wordlist import (
    DEFAULT_WORDLIST_PATH,
    generate_smart_candidates,
    load_wordlist_lines,
    resolve_wordlist,
)


class TestBundledWordlist:
    def test_bundled_file_exists_and_is_populated(self):
        assert DEFAULT_WORDLIST_PATH.exists()
        lines = load_wordlist_lines(DEFAULT_WORDLIST_PATH)
        assert len(lines) >= 30
        assert all(isinstance(x, str) and x for x in lines)

    def test_bundled_file_is_shipped(self):
        # sdist (MANIFEST.in) and wheel (package-data) must carry the file.
        manifest = (Path(__file__).resolve().parents[1] / "MANIFEST.in").read_text()
        assert "keychecker/data" in manifest
        pyproject = (Path(__file__).resolve().parents[1] / "pyproject.toml").read_text()
        assert "data/*.txt" in pyproject


class TestLoadWordlistLines:
    def test_strips_and_skips_blank_lines(self, tmp_path):
        f = tmp_path / "w.txt"
        f.write_text("alpha\n\n  beta  \n\n# comment-only is kept as text\n")
        assert load_wordlist_lines(f) == [
            "alpha",
            "beta",
            "# comment-only is kept as text",
        ]


class TestSmartCandidates:
    def test_generates_target_suffix_combinations(self):
        out = generate_smart_candidates(["acme"])
        assert "acme-backup" in out
        assert "acme-docs" in out
        assert "acme-internal" in out
        assert len(out) == 30  # 1 target x 30 suffixes

    def test_multiple_targets_and_skips_empty(self):
        out = generate_smart_candidates(["acme", "", "  ", "bob"])
        assert "acme-dev" in out
        assert "bob-dev" in out
        # 2 valid targets x 30 suffixes
        assert len(out) == 60


class TestResolveWordlist:
    def test_discovery_file_used_when_given(self, tmp_path):
        f = tmp_path / "w.txt"
        f.write_text("one\ntwo\n")
        out = resolve_wordlist(str(f), smart=False, targets=["acme"])
        assert out == ["one", "two"]

    def test_bundled_seed_used_when_no_file(self):
        out = resolve_wordlist(None, smart=False, targets=["acme"])
        seed = load_wordlist_lines(DEFAULT_WORDLIST_PATH)
        assert out == seed

    def test_smart_candidates_appended_after_file(self, tmp_path):
        f = tmp_path / "w.txt"
        f.write_text("one\nacme-backup\n")  # acme-backup dupes the generator
        out = resolve_wordlist(str(f), smart=True, targets=["acme"])
        # file entries first, generated appended, dedup keeps first occurrence
        assert out[0] == "one"
        assert "acme-backup" in out
        assert out.count("acme-backup") == 1
        assert "acme-docs" in out

    def test_no_discovery_and_no_smart_is_bundled_seed_only(self):
        out = resolve_wordlist(None, smart=False, targets=["acme"])
        assert "acme-backup" not in out

    def test_duplicates_within_file_deduped(self, tmp_path):
        f = tmp_path / "w.txt"
        f.write_text("one\none\none\n")
        assert resolve_wordlist(str(f), smart=False, targets=[]) == ["one"]


class TestCliValidation:
    """--smart-wordlist participates in the discovery-mode arg rules."""

    @staticmethod
    def _parser():
        from keychecker.cli import create_parser

        return create_parser()

    def test_smart_wordlist_alone_is_valid_discovery_mode(self, tmp_path):
        from keychecker.cli import validate_args

        key = tmp_path / "k"
        key.write_text("x")
        args = self._parser().parse_args(
            [str(key), "--validate", "github", "--smart-wordlist"]
        )
        validate_args(args)  # must not raise

    def test_neither_discovery_nor_smart_with_org_fails(self, tmp_path):
        from keychecker.cli import validate_args

        key = tmp_path / "k"
        key.write_text("x")
        args = self._parser().parse_args(
            [str(key), "--validate", "github", "--org", "acme"]
        )
        with pytest.raises(SystemExit) as exc:
            validate_args(args)
        assert exc.value.code == 1

    def test_missing_discovery_file_still_fails_even_with_smart(self, tmp_path):
        from keychecker.cli import validate_args

        key = tmp_path / "k"
        key.write_text("x")
        args = self._parser().parse_args(
            [
                str(key),
                "--validate",
                "github",
                "--discovery",
                str(tmp_path / "nope.txt"),
                "--smart-wordlist",
            ]
        )
        with pytest.raises(SystemExit) as exc:
            validate_args(args)
        assert exc.value.code == 1
