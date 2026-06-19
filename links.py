"""
Markdown link extraction and slug map construction.

Handles four link types:
  - Standard Markdown links:  [text](path.md)
  - Wiki-style cross-refs:    [[slug]]
  - Shell script refs:        bash /path/to/script.sh
  - Python script refs:       python3 /path/to/script.py
  - CLI tool references:      rclone, pandoc, jq, … (configurable via cli_tools)

Links inside fenced code blocks are intentionally ignored.
"""

from collections import defaultdict
from pathlib import Path

from .constants import (
    RE_MD_LINK, RE_WIKI_LINK, RE_TOOL_BASH, RE_TOOL_PY, RE_FM_NAME,
)


def build_slug_map(md_files: list, workspace: Path) -> dict:
    """Build a slug → [Path] mapping for all Markdown files in a workspace.

    Three slug sources are considered per file:
    1. Filename stem (e.g. ``my_doc.md`` → ``my_doc``)
    2. Relative-path stem (e.g. ``memory/my_doc.md`` → ``memory/my_doc``)
    3. YAML frontmatter ``name:`` field (if present)

    All slugs are lowercased.
    """
    slug_map: dict = defaultdict(list)
    for f in md_files:
        stems: set = set()
        stems.add(f.stem.lower())
        stems.add(str(f.relative_to(workspace).with_suffix("")).lower())
        try:
            content = f.read_text(encoding="utf-8", errors="replace")
            if content.startswith("---"):
                m = RE_FM_NAME.search(content)
                if m:
                    stems.add(m.group(1).strip().lower())
        except Exception:
            pass
        for slug in stems:
            if f not in slug_map[slug]:
                slug_map[slug].append(f)
    return dict(slug_map)


def extract_links(content: str) -> dict:
    """Extract all link references from a Markdown document.

    Returns a dict with keys:
    - ``md_links``   : list of {raw, line} — Markdown path links
    - ``wiki_links`` : list of {slug, line} — [[wiki]] references
    - ``tool_refs``  : list of {type, path, line} — bash/python3 script refs
    - ``cli_refs``   : list of {cli, line} — known CLI tool mentions

    Links inside fenced code blocks are excluded.
    Web URLs (http/https), mailto and bare anchors (#) are also excluded.
    """
    md_links, wiki_links, tool_refs, cli_refs = [], [], [], []

    # Identify which lines are inside fenced code blocks
    in_code = False
    code_lines: set = set()
    for i, line in enumerate(content.splitlines()):
        if line.strip().startswith("```"):
            in_code = not in_code
        if in_code:
            code_lines.add(i)

    def line_of(pos: int) -> int:
        return content[:pos].count("\n") + 1

    def is_code(pos: int) -> bool:
        return (line_of(pos) - 1) in code_lines

    for m in RE_MD_LINK.finditer(content):
        if is_code(m.start()):
            continue
        raw = m.group(2).strip()
        if raw.startswith(("http://", "https://", "mailto:", "ftp://", "#")):
            continue
        raw = raw.split("#")[0].strip()
        if raw:
            md_links.append({"raw": raw, "line": line_of(m.start())})

    for m in RE_WIKI_LINK.finditer(content):
        if is_code(m.start()):
            continue
        slug = m.group(1).strip()
        if slug:
            wiki_links.append({"slug": slug, "line": line_of(m.start())})

    for m in RE_TOOL_BASH.finditer(content):
        tool_refs.append({"type": "bash", "path": m.group(1), "line": line_of(m.start())})
    for m in RE_TOOL_PY.finditer(content):
        tool_refs.append({"type": "python3", "path": m.group(1), "line": line_of(m.start())})

    # CLI tool detection is handled in graph.py using a runtime-configurable
    # regex (build_cli_regex), so cli_refs is always empty here.

    return {
        "md_links": md_links,
        "wiki_links": wiki_links,
        "tool_refs": tool_refs,
        "cli_refs": cli_refs,
    }
