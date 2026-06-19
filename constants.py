"""
Constants, issue types, regex patterns, defaults, and ANSI codes.
"""

import re

# ── Package version ────────────────────────────────────────────────────────────

VERSION = "3.0.0"
_SCHEMA_VERSION = 3  # JSON index schema version (incremented on breaking changes)

# ── Defaults ───────────────────────────────────────────────────────────────────

DEFAULT_SIZE_WARN_KB  = 50
DEFAULT_SIZE_ERR_KB   = 200
DEFAULT_AGENTS_ROOT   = None  # None → auto-detect as workspace.parent (sibling workspaces)
DEFAULT_PROJECT_ROOT  = None  # None → not used; set explicitly if needed
DEFAULT_SIM_THRESHOLD = 0.50
DEFAULT_SIM_MIN_LINES = 15

BOOTSTRAP_CANDIDATES = [
    "AGENT_PROMPT.md",
    "MEMORY.md",
    "INDEX.md",
    "CLAUDE.md",
    "README.md",
]

CONFIG_FILENAME = ".md_graph_config.json"
INDEX_FILENAME  = ".md_graph_index.json"

# ── Regex patterns ─────────────────────────────────────────────────────────────

# Markdown link: [text](path)  — negative look-behind excludes images ![]()
RE_MD_LINK   = re.compile(r'(?<!!)\[([^\]]*)\]\(([^)\n]+)\)')
# Wiki-style cross-reference: [[slug]] or [[slug|alias]] or [[slug#anchor]]
RE_WIKI_LINK = re.compile(r'\[\[([^\]|#\n]+?)(?:[|#][^\]\n]*)?\]\]')
# Shell script invocations: bash /path/to/script.sh
RE_TOOL_BASH = re.compile(r'\bbash\s+([\w./${}@:/-]+\.sh)')
# Python script invocations: python3 /path/to/script.py
RE_TOOL_PY   = re.compile(r'\bpython3?\s+([\w./{}@:/-]+\.py)')
# Frontmatter name field (YAML): name: some-slug
# Note: CLI tool matching uses a dynamic regex built from config (see helpers.build_cli_regex).
RE_FM_NAME   = re.compile(r'^name:\s*(\S+)', re.MULTILINE)

# ── Issue type identifiers ─────────────────────────────────────────────────────

ERR  = "ERR"
WARN = "WARN"
INFO = "INFO"

BROKEN_LINK      = "BROKEN_LINK"
ORPHAN           = "ORPHAN"
SIZE_WARN_T      = "SIZE_WARN"
SIZE_ERR_T       = "SIZE_ERR"
AMBIGUOUS_SLUG   = "AMBIGUOUS_SLUG"
CROSS_AGENT      = "CROSS_AGENT"
CROSS_AGENT_TOOL = "CROSS_AGENT_TOOL"
TOOL_MISSING     = "TOOL_MISSING"
CLI_MISSING      = "CLI_MISSING"
NO_BOOTSTRAP     = "NO_BOOTSTRAP"
PROSE_HEAVY      = "PROSE_HEAVY"
SIMILAR_CONTENT  = "SIMILAR_CONTENT"
DEPTH_WARN       = "DEPTH_WARN"
DEPTH_ERR        = "DEPTH_ERR"

# ── ANSI color codes ───────────────────────────────────────────────────────────

RED  = "\033[91m"
YEL  = "\033[93m"
CYA  = "\033[96m"
GRN  = "\033[92m"
BOLD = "\033[1m"
DIM  = "\033[2m"
RST  = "\033[0m"
