"""
Terminal report and diff output.
"""

from collections import defaultdict
from pathlib import Path

from .constants import (
    ERR, WARN, INFO,
    BROKEN_LINK,
    RED, YEL, CYA, GRN, BOLD, DIM, RST,
)


def print_report(index: dict, args):
    """Print a coloured summary of linting results to stdout."""
    meta   = index["meta"]
    stats  = index["stats"]
    issues = index["issues"]

    ws_name     = Path(meta["workspace"]).name
    boot        = meta["bootstrap"] or "(no bootstrap)"
    environment = meta.get("environment", "unknown")
    fixable     = sum(1 for i in issues if i.get("type") == BROKEN_LINK and i.get("fix_target"))

    print(f"\n{BOLD}┌─ MD-Graph-Linter: {ws_name} {'─' * max(0, 44 - len(ws_name))}{RST}")
    print(f"│  Bootstrap  : {boot}  │  Mode: {environment}")
    ignored = stats.get("ignored_files", 0)
    ign_str = f"  │  {DIM}Ignored: {ignored}{RST}" if ignored else ""
    print(f"│  Files      : {stats['total_files']}{ign_str}  │  "
          f"Reachable: {stats['reachable']}/{stats['total_files']}  │  "
          f"Orphans: {stats['orphans']}  │  "
          f"Total: {stats['total_size_kb']:.1f} KB")
    print(f"│  Findings   : {RED}{stats['errors']} ERR{RST}  "
          f"{YEL}{stats['warnings']} WARN{RST}")
    if fixable:
        print(f"│  Auto-fix   : {GRN}{fixable} link(s) repairable{RST}  "
              f"{DIM}(--fix to apply, --dry-run for preview){RST}")
    print(f"{BOLD}└{'─' * 60}{RST}\n")

    if not issues:
        print(f"  {GRN}✅  No issues found.{RST}\n")
        return

    for level, color, prefix in [
        (ERR,  RED, "🔴 ERR "),
        (WARN, YEL, "🟡 WARN"),
        (INFO, CYA, "ℹ  INFO"),
    ]:
        lvl_issues = [i for i in issues if i["level"] == level]
        if not lvl_issues:
            continue
        if level == INFO and args.quiet:
            continue

        by_type: dict = defaultdict(list)
        for i in lvl_issues:
            by_type[i["type"]].append(i)

        print(f"{BOLD}{color}{prefix}{RST}  ({len(lvl_issues)} findings)")
        for typ, items in sorted(by_type.items()):
            print(f"  {color}[{typ}]{RST}  {len(items)}×")
            shown = items if len(items) <= 6 else items[:5]
            for item in shown:
                loc = item.get("file", "")
                if "line" in item:
                    loc = f"{loc}:{item['line']}"
                print(f"    {DIM}{loc}{RST}")
                print(f"      → {item['detail']}")
                fix = item.get("fix_target")
                sug = item.get("suggestion")
                if fix:
                    print(f"      {GRN}💡 Repairable: {fix}{RST}")
                elif sug:
                    print(f"      {YEL}💡 Suggestion: {sug}{RST}")
            if len(items) > 6:
                print(f"    {DIM}... and {len(items) - 5} more{RST}")
        print()

    # Top-10 files by size
    files = index["files"]
    top10 = sorted(files.items(), key=lambda x: x[1]["size_bytes"], reverse=True)[:10]
    print(f"{BOLD}Top-10 files by size:{RST}")
    for rel, fd in top10:
        rating  = fd["prose"]["rating"]
        p_ratio = fd["prose"]["ratio"] * 100
        pc      = RED if rating == "bulk-prose" else (YEL if rating == "prose-heavy" else GRN)
        depth_s = f" depth={fd['depth']}" if fd["reachable"] else ""
        reach   = f"{DIM}{depth_s}{RST}" if fd["reachable"] else f" {RED}[ORPHAN]{RST}"
        print(f"  {fd['size_kb']:7.1f} KB  "
              f"{pc}[{rating:<12s} {p_ratio:3.0f}%]{RST}  "
              f"{rel}{reach}")
    print()

    # Top similar pairs
    pairs = index.get("similar_pairs", [])[:10]
    if pairs:
        thresh = index["meta"]["config"]["sim_threshold"]
        print(f"{BOLD}Most similar file pairs (Jaccard ≥ {thresh:.0%}):{RST}")
        for p in pairs:
            pct = p["similarity"] * 100
            col = RED if pct >= 80 else YEL
            print(f"  {col}{pct:3.0f}%{RST}  {p['file_a']}")
            print(f"       ↔  {p['file_b']}  ({p['shared_lines']} shared lines)")
        print()


def print_diff(old: dict, new: dict):
    """Print a diff between two index snapshots."""
    old_files = set(old.get("files", {}).keys())
    new_files = set(new.get("files", {}).keys())
    changes   = []

    for f in sorted(new_files - old_files):
        changes.append(f"  {GRN}+ NEW       {RST} {f}")
    for f in sorted(old_files - new_files):
        changes.append(f"  {RED}- DELETED   {RST} {f}")
    for f in sorted(old_files & new_files):
        of, nf = old["files"][f], new["files"][f]
        if of.get("sha256") != nf.get("sha256"):
            delta = (nf["size_bytes"] - of["size_bytes"]) / 1024
            sign  = f"+{delta:.1f}" if delta >= 0 else f"{delta:.1f}"
            changes.append(f"  {YEL}~ CHANGED   {RST} {f}  ({sign} KB)")
        if of.get("reachable") and not nf.get("reachable"):
            changes.append(f"  {RED}→ ORPHANED  {RST} {f}")
        elif not of.get("reachable") and nf.get("reachable"):
            changes.append(f"  {GRN}→ REACHABLE {RST} {f}")

    ts = old["meta"].get("generated", "?")[:16]
    oe = old.get("stats", {}).get("errors", 0)
    ne = new.get("stats", {}).get("errors", 0)

    print(f"\n{BOLD}Diff since {ts}:{RST}")
    if changes:
        for c in changes:
            print(c)
    else:
        print("  No file changes.")
    print(f"  Errors: {oe} → {ne}")
    print()
