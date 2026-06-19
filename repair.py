"""
Broken-link repair: candidate suggestion and in-place auto-fix.

Suggestion strategy:
1. Search the **local workspace** for a file whose name or stem matches the
   broken target (dash/underscore normalised).
2. If not found locally, scan other agent workspaces under *agents_root*
   (lazy, at most *max_per_ws* files per workspace).

A single unambiguous match is presented as a *fix_target* (relative path inside
the workspace, or absolute path for cross-workspace targets).  Multiple matches
are reported as "ambiguous" without a fix target — the user must resolve them.

Auto-fix (apply_fixes):
  - Only BROKEN_LINK issues with a non-None *fix_target* are patched.
  - Markdown links:  ``](old)``  →  ``](new)``
  - Wiki links:      ``[[slug]]`` →  ``[slug](new)``
  - A ``.bak`` backup is written before any file is modified.
  - Lines are processed in reverse line-number order so earlier replacements
    do not shift the positions of later ones within the same file.
"""

import os
from collections import defaultdict
from pathlib import Path

from .constants import BROKEN_LINK, GRN, RED, RST, DIM
from .helpers import _path_exists


# ── Internal helpers ───────────────────────────────────────────────────────────

def _slug_variants(s: str) -> list:
    """Return normalised slug variants treating dashes and underscores as equivalent."""
    s = s.lower().strip()
    return list({s, s.replace("-", "_"), s.replace("_", "-")})


def _build_workspace_name_idx(md_files: list) -> dict:
    """Build a {stem/name → [Path]} index for fast local lookup."""
    idx: dict = defaultdict(list)
    for f in md_files:
        idx[f.stem.lower()].append(f)
        idx[f.name.lower()].append(f)
    return dict(idx)


def _build_cross_ws_idx(
    agents_root: Path,
    current_workspace: Path,
    max_per_ws: int = 300,
) -> dict:
    """Build a {stem/name → [Path]} index of MD files in *other* agent workspaces.

    Caps at *max_per_ws* files per workspace to avoid scanning huge corpora
    (e.g. a RAG knowledge base with thousands of documents).
    """
    idx: dict = defaultdict(list)
    try:
        for ws_dir in sorted(agents_root.iterdir()):
            if not ws_dir.is_dir():
                continue
            try:
                if ws_dir.resolve() == current_workspace.resolve():
                    continue
            except Exception:
                continue
            count = 0
            try:
                for f in ws_dir.rglob("*.md"):
                    if count >= max_per_ws:
                        break
                    idx[f.stem.lower()].append(f)
                    idx[f.name.lower()].append(f)
                    count += 1
            except (PermissionError, OSError):
                continue
    except (PermissionError, OSError):
        pass
    return dict(idx)


# ── Public API ─────────────────────────────────────────────────────────────────

def suggest_fix(
    raw_target: str,
    source_file: Path,
    workspace: Path,
    ws_name_idx: dict,
    cross_ws_idx_ref: list,
    agents_root: Path,
) -> tuple:
    """Find the best candidate file for a broken link target.

    Args:
        raw_target:        The broken path or slug as written in the document.
        source_file:       The file that contains the broken link.
        workspace:         The workspace root Path.
        ws_name_idx:       Local name index built by _build_workspace_name_idx().
        cross_ws_idx_ref:  A one-element list used as a lazy cache for the
                           cross-workspace index (pass [] on first call).
        agents_root:       Root directory containing all agent workspaces.

    Returns:
        (suggestion_str, fix_path_str) where:
        - *suggestion_str* is a human-readable suggestion or None.
        - *fix_path_str*   is the path to use for auto-fix:
            - relative to source_file.parent if target is in the workspace
            - absolute path if target is in another workspace
            - None if no unambiguous match was found
    """
    target_path = Path(raw_target.split("#")[0])
    target_stem = target_path.stem.lower()
    target_name = target_path.name.lower()
    variants    = _slug_variants(target_stem)

    # 1. Local workspace search
    matches: set = set()
    for v in variants:
        for m in ws_name_idx.get(v, []):
            matches.add(m)
    for m in ws_name_idx.get(target_name, []):
        matches.add(m)
    matches_list = list(matches)

    if len(matches_list) == 1:
        rel_path = os.path.relpath(matches_list[0], source_file.parent)
        return rel_path, rel_path
    elif len(matches_list) > 1:
        opts  = [str(m.relative_to(workspace)) for m in matches_list[:3]]
        extra = f" (+{len(matches_list) - 3} more)" if len(matches_list) > 3 else ""
        return f"ambiguous: {', '.join(opts)}{extra}", None

    # 2. Cross-workspace search (lazy init)
    if not cross_ws_idx_ref:
        cross_ws_idx_ref.append(_build_cross_ws_idx(agents_root, workspace))
    cross_idx = cross_ws_idx_ref[0]

    cross: set = set()
    for v in variants:
        for m in cross_idx.get(v, []):
            cross.add(m)
    for m in cross_idx.get(target_name, []):
        cross.add(m)
    cross_list = list(cross)

    if len(cross_list) == 1:
        abs_path = str(cross_list[0])
        return f"{abs_path} [cross-agent]", abs_path
    elif len(cross_list) > 1:
        opts = [str(m) for m in sorted(cross_list)[:3]]
        return f"ambiguous cross-agent: {', '.join(opts)}", None

    return None, None


def apply_fixes(workspace: Path, issues: list, dry_run: bool = False) -> int:
    """Apply unambiguous repair suggestions to files in-place.

    Only BROKEN_LINK issues with a non-None *fix_target* are processed.
    For each affected file a ``.bak`` backup is written before the first edit.

    Args:
        workspace: Workspace root; used to resolve relative file paths in issues.
        issues:    List of issue dicts as produced by run_linter().
        dry_run:   When True, print planned changes without writing any files.

    Returns:
        Number of links repaired (or that would be repaired in dry-run mode).
    """
    fixable = [i for i in issues if i.get("type") == BROKEN_LINK and i.get("fix_target")]
    if not fixable:
        print(f"  {DIM}No automatically repairable links found.{RST}")
        return 0

    by_file: dict = defaultdict(list)
    for issue in fixable:
        by_file[issue["file"]].append(issue)

    fixed_files = 0
    fixed_links = 0

    for rel_path, file_issues in sorted(by_file.items()):
        f = workspace / rel_path
        if not _path_exists(f):
            continue
        try:
            original = f.read_text(encoding="utf-8", errors="replace")
        except Exception:
            continue

        lines   = original.splitlines(keepends=True)
        changed = False

        # Process in reverse line order so earlier offsets stay valid
        for issue in sorted(file_issues, key=lambda x: x.get("line", 0), reverse=True):
            line_no   = issue.get("line", 0)
            if line_no < 1 or line_no > len(lines):
                continue
            idx       = line_no - 1
            line      = lines[idx]
            fix       = issue["fix_target"]
            link_type = issue.get("link_type", "md")
            raw       = issue.get("raw_target", "")

            if link_type == "md":
                old_str = f"]({raw})"
                new_str = f"]({fix})"
                if old_str in line:
                    lines[idx] = line.replace(old_str, new_str, 1)
                    changed     = True
                    fixed_links += 1
                    if dry_run:
                        print(f"  {GRN}[DRY-RUN]{RST} {rel_path}:{line_no}")
                        print(f"    {DIM}{raw}{RST}  →  {GRN}{fix}{RST}")

            elif link_type == "wiki":
                slug    = issue.get("raw_slug", raw)
                old_str = f"[[{slug}]]"
                new_str = f"[{slug}]({fix})"
                if old_str in line:
                    lines[idx] = line.replace(old_str, new_str, 1)
                    changed     = True
                    fixed_links += 1
                    if dry_run:
                        print(f"  {GRN}[DRY-RUN]{RST} {rel_path}:{line_no}")
                        print(f"    {DIM}[[{slug}]]{RST}  →  {GRN}[{slug}]({fix}){RST}")

        if changed and not dry_run:
            bak_path = f.with_suffix(f.suffix + ".bak")
            try:
                bak_path.write_text(original, encoding="utf-8")
                f.write_text("".join(lines), encoding="utf-8")
                fixed_files += 1
                print(f"  {GRN}✅ Fixed:{RST} {rel_path}  "
                      f"({len(file_issues)} link(s), backup: {bak_path.name})")
            except PermissionError:
                print(f"  {RED}Permission denied:{RST} {rel_path} "
                      f"— check file ownership or run with write privileges")

    label        = "[DRY-RUN] would fix" if dry_run else "Fixed"
    target_count = len(by_file) if dry_run else fixed_files
    print(f"\n  {GRN}{label}: {fixed_links} link(s) in {target_count} file(s).{RST}")
    return fixed_links
