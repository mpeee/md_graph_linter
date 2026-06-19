"""
Workspace configuration: load, save, and merge with CLI arguments.

Configuration is stored per-workspace in ``.md_graph_config.json``.
CLI arguments override loaded values; omitted CLI arguments fall back to
the stored (or default) config value.
"""

import json
import sys
from pathlib import Path

from .constants import (
    DEFAULT_SIZE_WARN_KB, DEFAULT_SIZE_ERR_KB,
    DEFAULT_AGENTS_ROOT, DEFAULT_PROJECT_ROOT,
    DEFAULT_SIM_THRESHOLD, DEFAULT_SIM_MIN_LINES,
    CONFIG_FILENAME, INDEX_FILENAME,
    YEL, DIM, RST,
)

# Default CLI tools to check for PATH availability.
# Common tools referenced in documentation workspaces.
# Override via the ``cli_tools`` key in .md_graph_config.json.
DEFAULT_CLI_TOOLS = [
    "rclone", "pandoc", "jq", "ffmpeg", "sox", "gh", "mlc", "rg",
]

CONFIG_DEFAULTS: dict = {
    # Cross-workspace link policy
    "allow_cross_agent": False,
    # File size thresholds (KB)
    "size_warn_kb":      DEFAULT_SIZE_WARN_KB,
    "size_err_kb":       DEFAULT_SIZE_ERR_KB,
    # Similarity detection
    "sim_threshold":     DEFAULT_SIM_THRESHOLD,
    "sim_min_lines":     DEFAULT_SIM_MIN_LINES,
    "no_sim":            False,
    # Reference depth limits (None = disabled)
    "depth_warn":        None,
    "depth_err":         None,
    # Bootstrap override (None = auto-detect)
    "bootstrap":         None,
    # Peer workspaces root (None = auto-detect as workspace.parent).
    # Set to an explicit path when peer workspaces live somewhere other
    # than the parent directory of the workspace being linted.
    "agents_root":       DEFAULT_AGENTS_ROOT,
    "project_root":      DEFAULT_PROJECT_ROOT,
    # Regex patterns matched against relative file paths to exclude files
    "ignore_patterns":   [],
    # CLI tools to check for PATH availability (names only, not paths)
    "cli_tools":         DEFAULT_CLI_TOOLS,
}

# Config keys that hold lists (require special merge handling)
_LIST_KEYS = {"ignore_patterns", "cli_tools"}


def load_config(workspace: Path) -> dict:
    """Load workspace config, filling missing keys from defaults.

    Returns a fully populated config dict.  Does not raise on I/O errors;
    a warning is printed and defaults are used instead.
    """
    cfg = dict(CONFIG_DEFAULTS)
    for k in _LIST_KEYS:
        cfg[k] = list(CONFIG_DEFAULTS[k])  # deep copy lists

    cfg_path = workspace / CONFIG_FILENAME
    if cfg_path.exists():
        try:
            user_cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
            for k, v in user_cfg.items():
                if k not in cfg:
                    continue
                if k in _LIST_KEYS:
                    if isinstance(v, list):
                        cfg[k] = v
                else:
                    cfg[k] = v
        except Exception as e:
            print(
                f"{YEL}Warning: could not read config ({cfg_path}): {e}{RST}",
                file=sys.stderr,
            )
    return cfg


def save_config(workspace: Path, cfg: dict):
    """Write config dict to <workspace>/.md_graph_config.json."""
    cfg_path = workspace / CONFIG_FILENAME
    cfg_path.write_text(json.dumps(cfg, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"  {DIM}Config saved: {cfg_path}{RST}\n")


def merge_args_with_config(args, cfg: dict):
    """Merge parsed CLI args with workspace config.

    CLI args take precedence.  Args left at ``None`` (argparse sentinel for
    "not provided") fall back to the config value.
    """
    scalar_map = {
        "allow_cross_agent": "allow_cross_agent",
        "size_warn":         "size_warn_kb",
        "size_err":          "size_err_kb",
        "sim_threshold":     "sim_threshold",
        "sim_min_lines":     "sim_min_lines",
        "no_sim":            "no_sim",
        "depth_warn":        "depth_warn",
        "depth_err":         "depth_err",
        "bootstrap":         "bootstrap",
        "agents_root":       "agents_root",
        "project_root":      "project_root",
    }
    for arg_key, cfg_key in scalar_map.items():
        if getattr(args, arg_key, None) is None:
            setattr(args, arg_key, cfg[cfg_key])

    # List fields: always taken from config (no CLI override)
    if not getattr(args, "ignore_patterns", None):
        args.ignore_patterns = cfg["ignore_patterns"]
    if not getattr(args, "cli_tools", None):
        args.cli_tools = cfg["cli_tools"]
