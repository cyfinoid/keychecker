"""
Repository-name wordlist resolution (PLAN 6.3/6.7).

Sources, merged and deduplicated in order:
1. a user-supplied ``--discovery`` file, or the bundled seed list when no
   file is given (PLAN 6.7 — discovery works out of the box)
2. ``--smart-wordlist`` candidates generated from the discovered
   username/organizations (PLAN 6.3)
"""

from pathlib import Path
from typing import Iterable, List, Optional

# Packaged seed list of repository names that commonly exist across
# organizations (kept generic on purpose — these are candidate NAMES to
# probe, not sensitive strings).
DEFAULT_WORDLIST_PATH = Path(__file__).parent / "data" / "default_wordlist.txt"

# Suffixes combined with discovered usernames/organizations for
# --smart-wordlist (e.g. "acme" -> "acme-backup", "acme-docs", ...).
SMART_SUFFIXES = [
    "backup",
    "backups",
    "config",
    "configs",
    "docs",
    "documentation",
    "internal",
    "infra",
    "infrastructure",
    "deploy",
    "deployment",
    "dev",
    "staging",
    "test",
    "sandbox",
    "demo",
    "scripts",
    "tools",
    "dotfiles",
    "private",
    "api",
    "web",
    "website",
    "app",
    "mobile",
    "core",
    "wiki",
    "notes",
    "home",
    "profile",
]


def load_wordlist_lines(path: Path) -> List[str]:
    """Read non-blank, stripped lines from a wordlist file."""
    lines: List[str] = []
    with open(path, "r") as f:
        for raw in f:
            line = raw.strip()
            if line:
                lines.append(line)
    return lines


def generate_smart_candidates(targets: Iterable[str]) -> List[str]:
    """Generate ``{target}-{suffix}`` candidates from usernames/orgs."""
    candidates: List[str] = []
    for target in targets:
        if not target:
            continue
        clean = target.strip()
        if not clean:
            continue
        for suffix in SMART_SUFFIXES:
            candidates.append(f"{clean}-{suffix}")
    return candidates


def resolve_wordlist(
    discovery_path: Optional[str],
    smart: bool,
    targets: Iterable[str],
) -> List[str]:
    """
    Resolve the effective repository-name wordlist (see module docstring).

    Args:
        discovery_path: ``--discovery`` file path, or None to use the
            bundled seed list.
        smart: whether ``--smart-wordlist`` candidates should be generated
            from ``targets``.
        targets: discovered usernames/organizations to generate from.

    Returns:
        Deduplicated candidate names, discovery/seed entries first,
        generated candidates appended.
    """
    names: List[str] = []
    seen: set = set()

    def add(entries: Iterable[str]) -> None:
        for entry in entries:
            clean = entry.strip() if isinstance(entry, str) else entry
            if clean and clean not in seen:
                seen.add(clean)
                names.append(clean)

    if discovery_path:
        add(load_wordlist_lines(Path(discovery_path)))
    else:
        add(load_wordlist_lines(DEFAULT_WORDLIST_PATH))
    if smart:
        add(generate_smart_candidates(targets))
    return names
