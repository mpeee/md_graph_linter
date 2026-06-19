"""
md_graph_linter — Markdown reference graph linter for agent workspaces.

Detects broken links, orphan files, reference depth violations, oversized files,
prose-heavy content, and near-duplicate files.  Supports both single-agent and
multi-agent workspace topologies.

Quick start:
    # From the command line (package directory as entry point):
    python3 /path/to/md_graph_linter/ ./my_workspace/

    # As a library:
    from md_graph_linter import run_linter
    result = run_linter(pathlib.Path("./my_workspace/"), args)
"""

from .constants import VERSION
from .graph import run_linter

__version__ = VERSION
__all__     = ["run_linter", "__version__"]
