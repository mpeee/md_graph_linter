# md-graph-linter

A Markdown reference graph linter for agent and documentation workspaces.

Checks that every cross-reference inside a workspace is valid, finds unreachable
files, and surfaces token-efficiency issues — useful wherever a tree of Markdown
files is consumed programmatically (LLM agents, documentation generators, wikis).

Works in both **single-agent** (one workspace) and **multi-agent** (peer
workspaces under a shared root) topologies.  The tool auto-detects which mode
applies and adjusts its checks accordingly.

## Features

| Check | Level | Description |
|---|---|---|
| `BROKEN_LINK` | ERR | `[text](path.md)` or `[[slug]]` points to a non-existent file |
| `AMBIGUOUS_SLUG` | WARN | `[[slug]]` matches multiple files — resolution requires inference |
| `ORPHAN` | WARN | File not reachable from the bootstrap via any reference chain |
| `CROSS_AGENT` | WARN | Link targets a peer workspace (multi-agent mode only) |
| `CROSS_AGENT_TOOL` | ERR | Script reference targets a peer workspace |
| `TOOL_MISSING` | ERR | Referenced script (`bash`/`python3`) does not exist |
| `CLI_MISSING` | WARN | Referenced CLI tool is not in `PATH` |
| `SIZE_WARN/ERR` | WARN/ERR | File exceeds the configured size threshold |
| `PROSE_HEAVY` | WARN | File contains > 55 % free-form prose — token-inefficient |
| `SIMILAR_CONTENT` | WARN | Two files share > 50 % content (Jaccard) — possible duplicate |
| `DEPTH_WARN/ERR` | WARN/ERR | Reference depth from bootstrap exceeds configured limit |

## Installation

```bash
# From source (no build step needed — just run the package directory)
git clone <repo-url>
python3 md_graph_linter/ ./my-workspace/

# Or install as a CLI tool
pip install .
md-graph-linter ./my-workspace/
```

Requires Python 3.10+.  No third-party dependencies.

## Quick start

```bash
# Lint a workspace
python3 md_graph_linter/ ./docs/

# Preview broken-link repair suggestions
python3 md_graph_linter/ ./docs/ --dry-run

# Apply unambiguous repairs in-place (creates .bak backups)
python3 md_graph_linter/ ./docs/ --fix

# Show only changes since the last run
python3 md_graph_linter/ ./docs/ --diff

# Sweep multiple workspaces
for d in agents/*/; do
  python3 md_graph_linter/ "$d" --quiet
done
```

## Broken-link repair

When a broken link is found the tool searches for a candidate file:

1. **Local workspace first** — looks for a file whose name or stem matches the
   broken target (dash ↔ underscore normalised).
2. **Peer workspaces** — only in multi-agent mode; searches other workspaces
   under `agents_root` (capped at 300 files per workspace).

A single unambiguous match is shown as **Repairable** (green) and can be applied
with `--fix`.  Multiple matches are shown as **Suggestion** (yellow) and require
manual resolution.

Wiki-links (`[[slug]]`) repaired with `--fix` are converted to standard
Markdown links (`[slug](relative/path.md)`) for unambiguous resolution.

## Configuration

Settings are persisted per-workspace in `.md_graph_config.json` and loaded
automatically.  CLI flags override stored values.  Save the current settings:

```bash
python3 md_graph_linter/ ./docs/ --size-warn 80 --depth-warn 5 --save-config --no-write
```

### Config schema

```json
{
  "allow_cross_agent": false,
  "size_warn_kb": 50,
  "size_err_kb": 200,
  "sim_threshold": 0.5,
  "sim_min_lines": 15,
  "no_sim": false,
  "depth_warn": null,
  "depth_err": null,
  "bootstrap": null,
  "agents_root": "/path/to/agents",
  "project_root": "/path/to/project",
  "ignore_patterns": [
    "/_archive",
    "\\.bak$"
  ],
  "cli_tools": ["rclone", "pandoc", "jq", "gh"]
}
```

### `ignore_patterns`

A list of regex patterns matched against the **relative file path** within the
workspace (`re.search`).  Files matching any pattern are excluded from scanning,
indexing, and issue reporting.

| Pattern | Effect |
|---|---|
| `/_archive` | Skip all `_archive/` subdirectories |
| `\\.bak$` | Skip `.bak` backup files |
| `^state/` | Skip the entire `state/` directory |
| `_draft\\.md$` | Skip files ending in `_draft.md` |
| `\\.SNAPSHOT\\.md$` | Skip auto-generated snapshots |

### `cli_tools`

List of CLI tool names to check for `PATH` availability.  Add any tools that
your workspace documents reference.  Default: `rclone, pandoc, jq, ffmpeg, sox, gh, mlc, rg`.

## Bootstrap detection

The linter locates the workspace entry point (bootstrap) by priority:

`AGENT_PROMPT.md` → `MEMORY.md` → `INDEX.md` → `CLAUDE.md` → `README.md`

Override with `--bootstrap <filename>` or set `"bootstrap"` in the config.

## Multi-agent vs. single-agent mode

The tool auto-detects the environment by checking whether `agents_root` contains
peer workspace directories alongside the current one.

| Mode | Cross-agent checks | Cross-workspace repair search |
|---|---|---|
| `single-agent` | Disabled | Disabled |
| `multi-agent` | Enabled (configurable) | Enabled |

## JSON index

Each run writes `<workspace>/.md_graph_index.json` — a git-trackable snapshot
of the file graph, sizes, SHA-256 hashes, prose ratings, and similar-file pairs.
Use `--diff` to show what changed since the last run.

## Module overview

```
md_graph_linter/
├── constants.py   — version, issue types, regex patterns, ANSI codes
├── prose.py       — prose ratio analysis
├── links.py       — link extraction, slug map
├── helpers.py     — utilities: hashing, bootstrap, path checks, env detection
├── repair.py      — broken-link suggestion and auto-fix
├── graph.py       — core linter (run_linter)
├── report.py      — terminal output
├── config.py      — config load / save / merge
├── __main__.py    — CLI argument parsing and entry point
└── __init__.py    — package init; exports run_linter, main
```

## License

MIT — see [LICENSE](LICENSE).
