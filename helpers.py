"""
Shared utility functions: file hashing, bootstrap detection, path helpers,
and runtime environment detection.
"""

import hashlib
import re
from pathlib import Path

from .constants import BOOTSTRAP_CANDIDATES


def sha256_short(path: Path) -> str:
    """Return the first 16 hex characters of the SHA-256 hash of a file."""
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()[:16]
    except Exception:
        return ""


def find_bootstrap(workspace: Path) -> "Path | None":
    """Locate the bootstrap file for a workspace using a priority list."""
    for name in BOOTSTRAP_CANDIDATES:
        p = workspace / name
        if p.exists():
            return p
    return None


def _is_relative_to(path: Path, base: Path) -> bool:
    """Return True if *path* is located inside *base*."""
    try:
        path.relative_to(base)
        return True
    except ValueError:
        return False


def _path_exists(path: Path) -> bool:
    """Return True if *path* exists.

    Returns True on PermissionError (conservative: do not flag as broken
    what we simply cannot verify due to access restrictions).
    """
    try:
        return path.exists()
    except PermissionError:
        return True


def detect_environment(agents_root: Path, workspace: Path) -> str:
    """Detect whether the workspace is part of a multi-agent setup.

    Returns ``"multi-agent"`` if *agents_root* exists and contains at least
    one peer directory besides *workspace*; ``"single-agent"`` otherwise.

    This affects:
    - Cross-agent link warnings (suppressed in single-agent mode).
    - Cross-workspace repair search (skipped in single-agent mode).
    - Report header messaging.
    """
    try:
        if not agents_root.exists() or not agents_root.is_dir():
            return "single-agent"
        peers = [
            d for d in agents_root.iterdir()
            if d.is_dir() and d.resolve() != workspace.resolve()
        ]
        return "multi-agent" if peers else "single-agent"
    except (PermissionError, OSError):
        return "single-agent"


def build_cli_regex(cli_tools: list) -> "re.Pattern | None":
    """Compile a word-boundary regex from a list of CLI tool names.

    Returns None if the list is empty.
    """
    if not cli_tools:
        return None
    pattern = r"\b(" + "|".join(re.escape(t) for t in cli_tools) + r")\b"
    return re.compile(pattern)
