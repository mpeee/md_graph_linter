"""
Prose-to-structure ratio analysis for Markdown files.

Agent-oriented Markdown should favour structured content (bullet lists, tables,
headers) over free-form prose, because structured text is more token-efficient
and easier for LLMs to parse.  This module computes a *prose ratio* and maps it
to a human-readable rating so callers can surface files that need reformatting.
"""

import re


def strip_frontmatter(content: str) -> str:
    """Remove YAML frontmatter block (--- ... ---) from the beginning of content."""
    if content.startswith("---"):
        end = content.find("\n---", 3)
        if end != -1:
            return content[end + 4:]
    return content


def compute_prose_ratio(content: str) -> tuple:
    """Compute the prose ratio of a Markdown document.

    Frontmatter and fenced code blocks are excluded from the analysis.

    Returns:
        (ratio, prose_lines, struct_lines) where *ratio* is in [0, 1]:
        0.0 = fully structured, 1.0 = pure prose.
    """
    text = strip_frontmatter(content)

    in_code = False
    clean_lines = []
    for line in text.splitlines():
        if line.strip().startswith("```"):
            in_code = not in_code
            continue
        if not in_code:
            clean_lines.append(line)

    prose = 0
    structured = 0
    for line in clean_lines:
        s = line.strip()
        if not s:
            continue
        if (
            s.startswith("#")
            or re.match(r"^[-*+]\s", s)
            or re.match(r"^\d+\.\s", s)
            or s.startswith("|")
            or s.startswith(">")
            or re.match(r"^[-*=_]{3,}\s*$", s)
            or re.match(r"^::", s)
        ):
            structured += 1
        else:
            prose += 1

    total = prose + structured
    ratio = prose / total if total > 0 else 0.0
    return ratio, prose, structured


def prose_rating(ratio: float) -> str:
    """Map a prose ratio to a rating label.

    Thresholds:
        < 0.35 → "structured"   (good)
        < 0.55 → "mixed"        (acceptable)
        < 0.75 → "prose-heavy"  (WARN)
        ≥ 0.75 → "bulk-prose"   (WARN, severe)
    """
    if ratio < 0.35:
        return "structured"
    elif ratio < 0.55:
        return "mixed"
    elif ratio < 0.75:
        return "prose-heavy"
    else:
        return "bulk-prose"
