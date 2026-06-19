"""
Core linter: builds the reference graph, detects broken links, orphans,
depth violations, and content similarity.
"""

import re
import shutil
from collections import defaultdict, deque
from datetime import datetime
from pathlib import Path

from .constants import (
    _SCHEMA_VERSION,
    ERR, WARN, INFO,
    BROKEN_LINK, ORPHAN, SIZE_WARN_T, SIZE_ERR_T, AMBIGUOUS_SLUG,
    CROSS_AGENT, CROSS_AGENT_TOOL, TOOL_MISSING, CLI_MISSING, NO_BOOTSTRAP,
    PROSE_HEAVY, SIMILAR_CONTENT, DEPTH_WARN, DEPTH_ERR,
    BOOTSTRAP_CANDIDATES,
)
from .prose import compute_prose_ratio, prose_rating, strip_frontmatter
from .links import extract_links, build_slug_map
from .helpers import (
    sha256_short, find_bootstrap, _is_relative_to, _path_exists,
    detect_environment, build_cli_regex,
)
from .repair import _build_workspace_name_idx, _slug_variants, suggest_fix


def run_linter(workspace: Path, args) -> dict:
    """Analyse a workspace and return a structured linting result.

    Args:
        workspace: Resolved workspace directory.
        args:      Parsed arguments / config namespace
                   (see :func:`config.merge_args_with_config`).

    Returns:
        A dict with keys ``meta``, ``stats``, ``files``, ``orphans``,
        ``similar_pairs``, ``issues``.  This dict is also serialised as
        the JSON index written to disk after linting.
    """
    workspace = workspace.resolve()
    # agents_root: explicit config value, or auto-detect as workspace.parent
    # (the conventional layout where peer workspaces are siblings).
    _ar_raw  = getattr(args, "agents_root", None)
    agents_root = Path(_ar_raw).resolve() if _ar_raw else workspace.parent
    issues: list = []

    # ── Environment detection ──────────────────────────────────────────────────
    environment = detect_environment(agents_root, workspace)
    is_multi_agent = (environment == "multi-agent")

    # ── CLI tools regex ────────────────────────────────────────────────────────
    cli_tools = getattr(args, "cli_tools", [])
    re_cli    = build_cli_regex(cli_tools)

    # ── Bootstrap detection ────────────────────────────────────────────────────
    bootstrap = None
    if args.bootstrap:
        bootstrap = (workspace / args.bootstrap).resolve()
        if not bootstrap.exists():
            issues.append({
                "level": ERR, "type": NO_BOOTSTRAP, "file": args.bootstrap,
                "detail": f"Specified bootstrap not found: {args.bootstrap}",
            })
            bootstrap = None
    else:
        bootstrap = find_bootstrap(workspace)
        if bootstrap is None:
            issues.append({
                "level": WARN, "type": NO_BOOTSTRAP, "file": str(workspace),
                "detail": (
                    f"No bootstrap found "
                    f"(searched: {', '.join(BOOTSTRAP_CANDIDATES)})"
                ),
            })

    # ── Ignore patterns ────────────────────────────────────────────────────────
    ignore_compiled = []
    for pat in getattr(args, "ignore_patterns", []):
        try:
            ignore_compiled.append(re.compile(pat))
        except re.error as e:
            import sys
            print(f"Warning: invalid ignore_pattern '{pat}': {e}", file=sys.stderr)

    def is_ignored(rel: str) -> bool:
        return any(p.search(rel) for p in ignore_compiled)

    all_md_files  = sorted(workspace.rglob("*.md"))
    md_files      = [f for f in all_md_files
                     if not is_ignored(str(f.relative_to(workspace)))]
    ignored_count = len(all_md_files) - len(md_files)

    # ── Index structures ───────────────────────────────────────────────────────
    slug_map         = build_slug_map(md_files, workspace)
    ws_name_idx      = _build_workspace_name_idx(md_files)
    # Lazy cross-workspace index; only populated when a broken link search
    # falls through local results.  Skipped in single-agent mode.
    cross_ws_idx_ref: list = [] if is_multi_agent else ["__disabled__"]

    cli_cache: dict = {}
    graph: dict     = defaultdict(set)
    file_data: dict = {}

    # ── Per-file analysis ──────────────────────────────────────────────────────
    for f in md_files:
        rel = str(f.relative_to(workspace))

        try:
            content = f.read_text(encoding="utf-8", errors="replace")
        except Exception as e:
            issues.append({"level": ERR, "type": "READ_ERROR", "file": rel, "detail": str(e)})
            continue

        stat       = f.stat()
        size_bytes = stat.st_size
        size_kb    = size_bytes / 1024
        mtime      = datetime.fromtimestamp(stat.st_mtime).isoformat()
        extracted  = extract_links(content)
        links_out: list      = []
        tool_refs_out: list  = []

        # ── Markdown links ─────────────────────────────────────────────────────
        for lk in extracted["md_links"]:
            raw, line = lk["raw"], lk["line"]
            if raw.startswith("/"):
                target = Path(raw).resolve()
            else:
                target = (f.parent / raw).resolve()

            in_workspace = _is_relative_to(target, workspace)
            in_agents    = _is_relative_to(target, agents_root)

            if in_workspace:
                if _path_exists(target):
                    rel_t = str(target.relative_to(workspace))
                    links_out.append(rel_t)
                    graph[rel].add(rel_t)
                else:
                    suggestion, fix_target = suggest_fix(
                        raw, f, workspace, ws_name_idx, cross_ws_idx_ref, agents_root
                    )
                    issues.append({
                        "level": ERR, "type": BROKEN_LINK,
                        "file": rel, "line": line,
                        "detail": f"File not found: {raw}",
                        "suggestion": suggestion,
                        "fix_target": fix_target,
                        "link_type": "md",
                        "raw_target": raw,
                    })

            elif in_agents and is_multi_agent:
                if _path_exists(target):
                    links_out.append(f"[cross-agent] {raw}")
                    if not args.allow_cross_agent:
                        is_tool = target.suffix in (".sh", ".py")
                        issues.append({
                            "level": ERR if is_tool else WARN,
                            "type": CROSS_AGENT_TOOL if is_tool else CROSS_AGENT,
                            "file": rel, "line": line,
                            "detail": (
                                f"Cross-agent {'tool' if is_tool else 'link'}: "
                                f"{raw} → {target}"
                            ),
                        })
                else:
                    suggestion, fix_target = suggest_fix(
                        raw, f, workspace, ws_name_idx, cross_ws_idx_ref, agents_root
                    )
                    issues.append({
                        "level": ERR, "type": BROKEN_LINK,
                        "file": rel, "line": line,
                        "detail": f"Cross-agent link, file missing: {raw} → {target}",
                        "suggestion": suggestion,
                        "fix_target": fix_target,
                        "link_type": "md",
                        "raw_target": raw,
                    })
                    links_out.append(f"[cross-agent/broken] {raw}")

            else:
                # Outside workspace (and outside peers root in single-agent mode)
                if _path_exists(target):
                    links_out.append(f"[extern] {raw}")
                    if not args.allow_cross_agent and is_multi_agent:
                        issues.append({
                            "level": INFO, "type": CROSS_AGENT,
                            "file": rel, "line": line,
                            "detail": f"External link (outside peer workspaces): {raw}",
                        })
                else:
                    suggestion, fix_target = suggest_fix(
                        raw, f, workspace, ws_name_idx, cross_ws_idx_ref, agents_root
                    )
                    issues.append({
                        "level": ERR, "type": BROKEN_LINK,
                        "file": rel, "line": line,
                        "detail": f"File not found: {raw}",
                        "suggestion": suggestion,
                        "fix_target": fix_target,
                        "link_type": "md",
                        "raw_target": raw,
                    })

        # ── Wiki links ─────────────────────────────────────────────────────────
        for wl in extracted["wiki_links"]:
            slug, line = wl["slug"], wl["line"]
            key     = slug.lower()
            matches = slug_map.get(key, [])

            if not matches:
                for v in _slug_variants(key):
                    if v != key and v in slug_map:
                        matches = slug_map[v]
                        break

            if not matches:
                suggestion, fix_target = suggest_fix(
                    slug, f, workspace, ws_name_idx, cross_ws_idx_ref, agents_root
                )
                issues.append({
                    "level": ERR, "type": BROKEN_LINK,
                    "file": rel, "line": line,
                    "detail": f"Wiki-link [[{slug}]]: no file found in workspace",
                    "suggestion": suggestion,
                    "fix_target": fix_target,
                    "link_type": "wiki",
                    "raw_target": slug,
                    "raw_slug":   slug,
                })
            elif len(matches) > 1:
                names = [str(m.relative_to(workspace)) for m in matches]
                issues.append({
                    "level": WARN, "type": AMBIGUOUS_SLUG,
                    "file": rel, "line": line,
                    "detail": (
                        f"Wiki-link [[{slug}]] is ambiguous — {len(matches)} matches: "
                        f"{', '.join(names)}. "
                        f"Agent must infer the target (extra tokens)."
                    ),
                })
                for m in matches:
                    try:
                        rt = str(m.relative_to(workspace))
                        links_out.append(rt)
                        graph[rel].add(rt)
                    except ValueError:
                        pass
            else:
                target_md = matches[0]
                try:
                    rt = str(target_md.relative_to(workspace))
                    links_out.append(rt)
                    graph[rel].add(rt)
                except ValueError:
                    links_out.append(f"[cross-agent] [[{slug}]]")
                    if not args.allow_cross_agent and is_multi_agent:
                        issues.append({
                            "level": WARN, "type": CROSS_AGENT,
                            "file": rel, "line": line,
                            "detail": f"Wiki-link [[{slug}]] → cross-agent: {target_md}",
                        })

        # ── Tool references (bash / python3) ───────────────────────────────────
        for tr in extracted["tool_refs"]:
            tp_raw, line = tr["path"], tr["line"]
            if tp_raw.startswith("/"):
                tp = Path(tp_raw)
            else:
                tp = (f.parent / tp_raw).resolve()

            tool_refs_out.append(f"{tr['type']} {tp_raw}")

            in_other_agent = (
                is_multi_agent
                and _is_relative_to(tp, agents_root)
                and not _is_relative_to(tp, workspace)
            )
            if in_other_agent and not args.allow_cross_agent:
                issues.append({
                    "level": ERR, "type": CROSS_AGENT_TOOL,
                    "file": rel, "line": line,
                    "detail": f"Tool reference to another agent: {tr['type']} {tp_raw}",
                })
            elif not _path_exists(tp):
                issues.append({
                    "level": ERR, "type": TOOL_MISSING,
                    "file": rel, "line": line,
                    "detail": f"Tool not found: {tr['type']} {tp_raw} → {tp}",
                })

        # ── CLI tools ──────────────────────────────────────────────────────────
        if re_cli:
            seen_cli: set = set()
            for m in re_cli.finditer(content):
                cli = m.group(1)
                if cli not in seen_cli:
                    seen_cli.add(cli)
                    if cli not in cli_cache:
                        cli_cache[cli] = shutil.which(cli) is not None
                    if not cli_cache[cli]:
                        issues.append({
                            "level": WARN, "type": CLI_MISSING,
                            "file": rel,
                            "detail": f"CLI tool not in PATH: {cli}",
                        })
                    entry = f"cli:{cli}"
                    if entry not in tool_refs_out:
                        tool_refs_out.append(entry)

        # ── File size ──────────────────────────────────────────────────────────
        if size_kb > args.size_err:
            issues.append({
                "level": ERR, "type": SIZE_ERR_T, "file": rel,
                "detail": f"{size_kb:.1f} KB > ERR threshold {args.size_err} KB",
            })
        elif size_kb > args.size_warn:
            issues.append({
                "level": WARN, "type": SIZE_WARN_T, "file": rel,
                "detail": f"{size_kb:.1f} KB > WARN threshold {args.size_warn} KB",
            })

        # ── Prose ratio ────────────────────────────────────────────────────────
        prose_ratio, prose_lines, struct_lines = compute_prose_ratio(content)
        rating = prose_rating(prose_ratio)
        if rating in ("prose-heavy", "bulk-prose"):
            issues.append({
                "level": WARN, "type": PROSE_HEAVY, "file": rel,
                "detail": (
                    f"Prose ratio {prose_ratio * 100:.0f}% [{rating}] — "
                    f"{prose_lines} prose lines vs. {struct_lines} structured. "
                    f"Token-inefficient: replace free text with bullet points."
                ),
            })

        # Normalised line set for similarity check (not persisted in index)
        sim_lines: set = set()
        if not args.no_sim:
            text_clean = strip_frontmatter(content)
            for ln in text_clean.splitlines():
                s = ln.strip().lower()
                if len(s) > 12:
                    sim_lines.add(s)

        file_data[rel] = {
            "size_bytes": size_bytes,
            "size_kb":    round(size_kb, 2),
            "mtime":      mtime,
            "sha256":     sha256_short(f),
            "reachable":  False,
            "depth":      -1,
            "links_out":  links_out,
            "links_in":   [],
            "tool_refs":  tool_refs_out,
            "prose": {
                "ratio":        round(prose_ratio, 3),
                "rating":       rating,
                "prose_lines":  prose_lines,
                "struct_lines": struct_lines,
            },
            "_sim_lines": sim_lines,  # temporary; stripped before serialisation
        }

    # ── Backlinks ──────────────────────────────────────────────────────────────
    for src, targets in graph.items():
        for tgt in targets:
            if tgt in file_data and src not in file_data[tgt]["links_in"]:
                file_data[tgt]["links_in"].append(src)

    # ── BFS reachability + depth check ────────────────────────────────────────
    orphans: list = []
    if bootstrap and bootstrap.exists():
        try:
            boot_rel = str(bootstrap.relative_to(workspace))
            visited  = {boot_rel: 0}
            q        = deque([boot_rel])
            while q:
                cur = q.popleft()
                for nb in graph.get(cur, set()):
                    if nb not in visited and nb in file_data:
                        visited[nb] = visited[cur] + 1
                        q.append(nb)
            for rel, fd in file_data.items():
                if rel in visited:
                    fd["reachable"] = True
                    fd["depth"] = visited[rel]
                    d = visited[rel]
                    if args.depth_err and d > args.depth_err:
                        issues.append({
                            "level": ERR, "type": DEPTH_ERR, "file": rel,
                            "detail": (
                                f"Reference depth {d} exceeds ERR threshold "
                                f"{args.depth_err} (hops from bootstrap)."
                            ),
                        })
                    elif args.depth_warn and d > args.depth_warn:
                        issues.append({
                            "level": WARN, "type": DEPTH_WARN, "file": rel,
                            "detail": (
                                f"Reference depth {d} exceeds WARN threshold "
                                f"{args.depth_warn} (hops from bootstrap)."
                            ),
                        })
                else:
                    orphans.append(rel)
                    issues.append({
                        "level": WARN, "type": ORPHAN, "file": rel,
                        "detail": "Not reachable from bootstrap (orphan)",
                    })
        except ValueError:
            pass

    # ── Pairwise Jaccard similarity check ─────────────────────────────────────
    similar_pairs: list = []
    if not args.no_sim:
        candidates = [
            (rel, fd["_sim_lines"])
            for rel, fd in file_data.items()
            if len(fd["_sim_lines"]) >= args.sim_min_lines
        ]
        n = len(candidates)
        for i in range(n):
            rel_a, set_a = candidates[i]
            len_a = len(set_a)
            for j in range(i + 1, n):
                rel_b, set_b = candidates[j]
                len_b = len(set_b)
                if min(len_a, len_b) / max(len_a, len_b) < 0.15:
                    continue
                inter = len(set_a & set_b)
                if inter == 0:
                    continue
                union   = len_a + len_b - inter
                jaccard = inter / union if union > 0 else 0.0
                if jaccard >= args.sim_threshold:
                    similar_pairs.append({
                        "file_a":       rel_a,
                        "file_b":       rel_b,
                        "similarity":   round(jaccard, 3),
                        "shared_lines": inter,
                    })
                    issues.append({
                        "level": WARN, "type": SIMILAR_CONTENT,
                        "file": rel_a,
                        "detail": (
                            f"Similarity {jaccard * 100:.0f}% with '{rel_b}' "
                            f"({inter} shared lines). Possible duplicate / stale copy."
                        ),
                    })
        similar_pairs.sort(key=lambda x: x["similarity"], reverse=True)

    for fd in file_data.values():
        fd.pop("_sim_lines", None)

    errs      = [i for i in issues if i["level"] == ERR]
    warns     = [i for i in issues if i["level"] == WARN]
    total_size = sum(fd["size_bytes"] for fd in file_data.values())

    return {
        "meta": {
            "schema_version": _SCHEMA_VERSION,
            "generated":      datetime.now().isoformat(),
            "workspace":      str(workspace),
            "environment":    environment,
            "bootstrap":      (
                str(bootstrap.relative_to(workspace))
                if bootstrap and bootstrap.exists()
                else None
            ),
            "agents_root": str(agents_root),
            "config": {
                "allow_cross_agent": args.allow_cross_agent,
                "size_warn_kb":      args.size_warn,
                "size_err_kb":       args.size_err,
                "sim_threshold":     args.sim_threshold,
                "sim_min_lines":     args.sim_min_lines,
                "no_sim":            args.no_sim,
                "depth_warn":        args.depth_warn,
                "depth_err":         args.depth_err,
            },
        },
        "stats": {
            "total_files":   len(file_data),
            "ignored_files": ignored_count,
            "total_size_kb": round(total_size / 1024, 2),
            "reachable":     sum(1 for fd in file_data.values() if fd["reachable"]),
            "orphans":       len(orphans),
            "errors":        len(errs),
            "warnings":      len(warns),
            "similar_pairs": len(similar_pairs),
        },
        "files":         file_data,
        "orphans":       orphans,
        "similar_pairs": similar_pairs,
        "issues":        issues,
    }
