"""
Command-line entry point.

Usage:
    python3 /path/to/md_graph_linter/  <workspace> [options]
    python3 -m md_graph_linter          <workspace> [options]
"""

import sys
import os

# When invoked as `python3 /path/to/md_graph_linter/` the interpreter runs
# this file without a package context (__package__ is None), so relative
# imports fail.  Bootstrap: add the parent directory to sys.path and
# re-invoke via runpy so that relative imports work on the second run.
if __package__ is None or __package__ == "":
    _here = os.path.dirname(os.path.abspath(__file__))
    _parent = os.path.dirname(_here)
    if _parent not in sys.path:
        sys.path.insert(0, _parent)
    import runpy
    runpy.run_module(os.path.basename(_here), run_name="__main__", alter_sys=True)
    sys.exit()

import argparse
import json
from pathlib import Path

from .constants import (
    DEFAULT_SIZE_WARN_KB, DEFAULT_SIZE_ERR_KB,
    DEFAULT_SIM_THRESHOLD, DEFAULT_SIM_MIN_LINES,
    DEFAULT_AGENTS_ROOT, DEFAULT_PROJECT_ROOT,
    VERSION,
    YEL, GRN, BOLD, RST,
)
from .config import (
    load_config, save_config, merge_args_with_config,
    CONFIG_FILENAME, INDEX_FILENAME,
)
from .graph import run_linter
from .report import print_report, print_diff
from .repair import apply_fixes


def main():
    ap = argparse.ArgumentParser(
        prog="md_graph_linter",
        description=(
            "Markdown reference graph linter for agent workspaces.\n"
            "Checks link integrity, orphan detection, file sizes, prose ratio, "
            "content similarity, and tool references."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            f"Workspace config: <workspace>/{CONFIG_FILENAME}\n"
            f"  Settings are loaded automatically; CLI flags override them.\n"
            f"  Save the current settings with --save-config.\n\n"
            f"Auto-repair:\n"
            f"  --dry-run   show repairable links without writing\n"
            f"  --fix       apply unambiguous repairs in-place (creates .bak backups)\n\n"
            f"Examples:\n"
            f"  # Lint a workspace\n"
            f"  python3 md_graph_linter/ ./docs/\n\n"
            f"  # Preview broken-link repairs\n"
            f"  python3 md_graph_linter/ ./docs/ --dry-run\n\n"
            f"  # Apply repairs\n"
            f"  python3 md_graph_linter/ ./docs/ --fix\n\n"
            f"  # Sweep multiple workspaces\n"
            f"  for d in workspaces/*/; do python3 md_graph_linter/ \"$d\" --quiet; done\n\n"
            f"  # Save config and skip similarity check (large workspace)\n"
            f"  python3 md_graph_linter/ ./docs/ --no-sim --save-config --no-write\n"
        ),
    )
    ap.add_argument("workspace",
                    help="Workspace directory to lint")
    ap.add_argument("--version", action="version", version=f"md_graph_linter {VERSION}")
    ap.add_argument("--bootstrap", default=None,
                    help="Bootstrap file name relative to workspace (default: auto-detect)")
    ap.add_argument("--index", default=None,
                    help=f"JSON index output path (default: <workspace>/{INDEX_FILENAME})")
    ap.add_argument("--size-warn", type=float, default=None,
                    help=f"WARN threshold in KB (default: {DEFAULT_SIZE_WARN_KB})")
    ap.add_argument("--size-err", type=float, default=None,
                    help=f"ERR threshold in KB (default: {DEFAULT_SIZE_ERR_KB})")
    ap.add_argument("--agents-root", default=None,
                    help="Root directory containing peer workspaces (default: workspace.parent)")
    ap.add_argument("--project-root", default=None,
                    help="Project root directory (optional; stored in config only)")
    ap.add_argument("--allow-cross-agent", default=None, action="store_true",
                    help="Allow cross-workspace links (check existence only, suppress WARN/ERR)")
    ap.add_argument("--sim-threshold", type=float, default=None,
                    help=f"Similarity threshold 0–1 (default: {DEFAULT_SIM_THRESHOLD})")
    ap.add_argument("--sim-min-lines", type=int, default=None,
                    help=f"Minimum line count for similarity check (default: {DEFAULT_SIM_MIN_LINES})")
    ap.add_argument("--no-sim", default=None, action="store_true",
                    help="Disable similarity check (speeds up large workspaces)")
    ap.add_argument("--depth-warn", type=int, default=None,
                    help="Warn when reference depth exceeds N hops from bootstrap")
    ap.add_argument("--depth-err", type=int, default=None,
                    help="Error when reference depth exceeds N hops from bootstrap")
    ap.add_argument("--diff", action="store_true",
                    help="Show changes since the last index was written")
    ap.add_argument("--check-urls", action="store_true",
                    help="Validate web URLs (optional, slow)")
    ap.add_argument("--no-write", action="store_true",
                    help="Do not write the JSON index to disk")
    ap.add_argument("--save-config", action="store_true",
                    help="Save current settings to <workspace>/.md_graph_config.json")
    ap.add_argument("--quiet", action="store_true",
                    help="Suppress INFO-level findings")
    ap.add_argument("--fix", action="store_true",
                    help="Apply unambiguous broken-link repairs in-place (.bak backup created)")
    ap.add_argument("--dry-run", action="store_true",
                    help="Preview repairs without writing (implies no index write)")
    args = ap.parse_args()

    workspace = Path(args.workspace).resolve()
    if not workspace.is_dir():
        print(f"Error: directory not found: {workspace}", file=sys.stderr)
        sys.exit(2)

    cfg = load_config(workspace)
    merge_args_with_config(args, cfg)

    if args.save_config:
        new_cfg = {
            "allow_cross_agent": args.allow_cross_agent,
            "size_warn_kb":      args.size_warn,
            "size_err_kb":       args.size_err,
            "sim_threshold":     args.sim_threshold,
            "sim_min_lines":     args.sim_min_lines,
            "no_sim":            args.no_sim,
            "depth_warn":        args.depth_warn,
            "depth_err":         args.depth_err,
            "bootstrap":         args.bootstrap,
            "agents_root":       args.agents_root,
            "project_root":      args.project_root,
            "ignore_patterns":   getattr(args, "ignore_patterns", []),
            "cli_tools":         getattr(args, "cli_tools", []),
        }
        try:
            save_config(workspace, new_cfg)
        except PermissionError:
            print(
                f"{YEL}No write permission for config — "
                f"check directory ownership or run with appropriate privileges.{RST}",
                file=sys.stderr,
            )

    index_path = Path(args.index) if args.index else workspace / INDEX_FILENAME

    old_index = None
    if args.diff and index_path.exists():
        try:
            old_index = json.loads(index_path.read_text(encoding="utf-8"))
        except Exception:
            pass

    index = run_linter(workspace, args)

    if args.diff and old_index:
        print_diff(old_index, index)

    print_report(index, args)

    # Auto-repair
    if args.fix or args.dry_run:
        print(f"\n{BOLD}Auto-repair:{RST}")
        apply_fixes(workspace, index["issues"], dry_run=args.dry_run)

    # Write index (skip on dry-run to avoid stale repair state in index)
    if not args.no_write and not args.dry_run:
        try:
            index_path.write_text(
                json.dumps(index, indent=2, ensure_ascii=False), encoding="utf-8"
            )
            from .constants import DIM
            print(f"  {DIM}Index written: {index_path}{RST}\n")
        except PermissionError:
            print(
                f"{YEL}No write permission for index — "
                f"check directory ownership or run with appropriate privileges.{RST}",
                file=sys.stderr,
            )

    sys.exit(1 if index["stats"]["errors"] > 0 else 0)


if __name__ == "__main__":
    main()
