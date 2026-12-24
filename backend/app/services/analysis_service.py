import json
import re
from collections import Counter, defaultdict, deque
from datetime import datetime, timezone
from pathlib import Path

from app.config import INDEX_MAX_FILE_BYTES, REPOSITORIES_DIR
from app.db import get_connection
from app.services.gemini_service import _headers, _normalize_model_name, _post_with_retry
from app.config import GEMINI_CHAT_MODEL, validate_gemini_config
from app.services.repository_service import is_valid_git_worktree, resolve_repository_path

_ENTRY_POINT_NAMES = {
    "main.py",
    "app.py",
    "server.py",
    "manage.py",
    "index.js",
    "index.ts",
    "index.tsx",
    "index.jsx",
    "server.js",
    "server.ts",
    "app.js",
    "app.ts",
    "app.tsx",
    "page.tsx",
    "page.jsx",
    "layout.tsx",
    "main.go",
    "main.rs",
    "index.html",
    "dockerfile",
}

_SECURITY_RULES: list[dict] = [
    {
        "id": "SEC001",
        "severity": "high",
        "category": "security",
        "title": "Possible hardcoded secret or API key",
        "pattern": re.compile(
            r"""(?i)(?:api[_-]?key|secret[_-]?key|password|passwd|access[_-]?token|private[_-]?key)\s*[:=]\s*["']([A-Za-z0-9_\-./+=]{12,})["']"""
        ),
        "exclude": re.compile(r"(?i)(example|placeholder|your[_-]|changeme|dummy|test|xxx|\*{3}|env)"),
        "recommendation": "Move secrets into environment variables (.env) and ensure .env is in .gitignore.",
    },
    {
        "id": "SEC002",
        "severity": "high",
        "category": "security",
        "title": "Dynamic code execution (eval/exec)",
        "pattern": re.compile(r"\b(?:eval|exec)\s*\("),
        "languages": {"Python", "JavaScript", "TypeScript", "JSX", "TSX", "PHP"},
        "recommendation": "Avoid eval/exec on untrusted input; use safer parsers (e.g., ast.literal_eval or JSON.parse).",
    },
    {
        "id": "SEC003",
        "severity": "high",
        "category": "security",
        "title": "Unsafe HTML injection sink",
        "pattern": re.compile(r"(?:dangerouslySetInnerHTML|\.innerHTML\s*=|document\.write\s*\()"),
        "languages": {"JavaScript", "TypeScript", "JSX", "TSX", "HTML"},
        "recommendation": "Escape or sanitize HTML content (e.g., DOMPurify) or render safe text nodes.",
    },
    {
        "id": "SEC004",
        "severity": "high",
        "category": "security",
        "title": "Subprocess invoked with shell=True",
        "pattern": re.compile(r"subprocess\.\w+\([^)]*shell\s*=\s*True"),
        "languages": {"Python"},
        "recommendation": "Pass command arguments as a list with shell=False to prevent command injection.",
    },
    {
        "id": "SEC005",
        "severity": "high",
        "category": "security",
        "title": "Possible SQL string formatting",
        "pattern": re.compile(
            r"""(?i)(?:execute|query)\s*\(\s*(?:f["'].*(?:SELECT|INSERT|UPDATE|DELETE)|["'].*(?:SELECT|INSERT|UPDATE|DELETE).*%\s*)"""
        ),
        "languages": {"Python", "JavaScript", "TypeScript", "PHP"},
        "recommendation": "Use parameterized SQL queries with bound placeholders instead of string interpolation.",
    },
    {
        "id": "SEC006",
        "severity": "medium",
        "category": "security",
        "title": "Wildcard CORS origin (*)",
        "pattern": re.compile(r"""(?i)(?:allow_origins|origin)\s*[:=]\s*\[?\s*["']\*["']"""),
        "recommendation": "Restrict CORS origins to trusted frontend domains in production.",
    },
    {
        "id": "SEC007",
        "severity": "medium",
        "category": "security",
        "title": "Insecure HTTP link to external host",
        "pattern": re.compile(r"""http://(?!(?:localhost|127\.0\.0\.1|0\.0\.0\.0|\[::1\]|example\.com|www\.w3\.org))[A-Za-z0-9.-]+"""),
        "recommendation": "Prefer HTTPS URLs for external endpoints and resources.",
    },
    {
        "id": "SEC008",
        "severity": "medium",
        "category": "quality",
        "title": "Broad bare except block",
        "pattern": re.compile(r"^\s*except\s*:"),
        "languages": {"Python"},
        "recommendation": "Catch specific exception types so unexpected errors are not silently swallowed.",
    },
    {
        "id": "QUA001",
        "severity": "info",
        "category": "quality",
        "title": "TODO / FIXME / HACK marker",
        "pattern": re.compile(r"(?:#|//|<!--|/\*)\s*(?:TODO|FIXME|HACK|XXX)\b"),
        "recommendation": "Track unresolved notes in issues or resolve them before release.",
    },
]

_LONG_FILE_THRESHOLD = 400
_LONG_FUNCTION_THRESHOLD = 80
_DUP_WINDOW_LINES = 6
_DUP_MIN_CHARS = 120
_SEVERITY_ORDER = {"high": 0, "medium": 1, "low": 2, "info": 3}


def _get_repo_record(owner: str, repo: str) -> dict:
    resolve_repository_path(owner, repo)
    full_name = f"{owner}/{repo}"
    with get_connection() as connection:
        row = connection.execute(
            "SELECT * FROM cloned_repositories WHERE full_name = ?",
            (full_name,),
        ).fetchone()
    if row is None:
        raise FileNotFoundError(f"Repository '{full_name}' has not been cloned yet.")
    return dict(row)


def _parse_package_json(path: Path) -> list[dict]:
    try:
        data = json.loads(path.read_text(encoding="utf-8", errors="replace"))
    except Exception:
        return []
    deps: list[dict] = []
    for section, scope in (("dependencies", "runtime"), ("devDependencies", "dev")):
        items = data.get(section)
        if isinstance(items, dict):
            for name, version in sorted(items.items()):
                deps.append(
                    {
                        "ecosystem": "npm",
                        "name": str(name),
                        "version": str(version),
                        "scope": scope,
                        "source": path.name,
                    }
                )
    return deps


def _parse_requirements_txt(path: Path) -> list[dict]:
    deps: list[dict] = []
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except Exception:
        return []
    for raw in lines:
        line = raw.split("#", 1)[0].strip()
        if not line or line.startswith("-"):
            continue
        match = re.match(r"^([A-Za-z0-9_.\-\[\]]+)\s*(.*)$", line)
        if match:
            deps.append(
                {
                    "ecosystem": "pip",
                    "name": match.group(1),
                    "version": match.group(2).strip() or "unspecified",
                    "scope": "runtime",
                    "source": path.name,
                }
            )
    return deps


def _parse_pyproject_toml(path: Path) -> list[dict]:
    deps: list[dict] = []
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except Exception:
        return []
    in_deps = False
    for raw in text.splitlines():
        stripped = raw.strip()
        if stripped.startswith("["):
            in_deps = False
            continue
        if re.match(r"^dependencies\s*=\s*\[", stripped):
            in_deps = True
            inline = stripped.split("[", 1)[1]
            if "]" in inline:
                in_deps = False
                inline = inline.split("]", 1)[0]
            for item in re.findall(r"""["']([^"']+)["']""", inline):
                match = re.match(r"^([A-Za-z0-9_.\-\[\]]+)\s*(.*)$", item.strip())
                if match:
                    deps.append(
                        {
                            "ecosystem": "python",
                            "name": match.group(1),
                            "version": match.group(2).strip() or "unspecified",
                            "scope": "runtime",
                            "source": path.name,
                        }
                    )
            continue
        if in_deps:
            if "]" in stripped:
                in_deps = False
                stripped = stripped.split("]", 1)[0]
            for item in re.findall(r"""["']([^"']+)["']""", stripped):
                match = re.match(r"^([A-Za-z0-9_.\-\[\]]+)\s*(.*)$", item.strip())
                if match:
                    deps.append(
                        {
                            "ecosystem": "python",
                            "name": match.group(1),
                            "version": match.group(2).strip() or "unspecified",
                            "scope": "runtime",
                            "source": path.name,
                        }
                    )
    return deps


def _collect_dependencies(repo_root: Path, indexed_paths: list[str]) -> list[dict]:
    deps: list[dict] = []
    seen: set[tuple[str, str, str]] = set()
    for rel_path in indexed_paths:
        lower_name = Path(rel_path).name.lower()
        full_path = (repo_root / rel_path).resolve()
        if not full_path.is_relative_to(repo_root) or not full_path.is_file():
            continue

        parsed: list[dict] = []
        if lower_name == "package.json":
            parsed = _parse_package_json(full_path)
        elif lower_name.startswith("requirements") and lower_name.endswith(".txt"):
            parsed = _parse_requirements_txt(full_path)
        elif lower_name == "pyproject.toml":
            parsed = _parse_pyproject_toml(full_path)

        for dep in parsed:
            dep["source"] = rel_path
            key = (dep["ecosystem"], dep["name"].lower(), dep["source"])
            if key not in seen:
                seen.add(key)
                deps.append(dep)
    return deps


def _build_internal_edges(file_rows, symbol_rows) -> list[dict]:
    indexed_paths = [r["rel_path"] for r in file_rows]
    internal_edges: list[dict] = []
    seen_edges: set[tuple[str, str]] = set()
    file_stem_map = {
        Path(p).stem.lower(): p for p in indexed_paths if Path(p).stem
    }
    for sym in symbol_rows:
        if sym["kind"] != "import":
            continue
        target = sym["name"].strip()
        if not target:
            continue
        cleaned = target.lstrip("./").split("/")[-1].split(".")[0].lower()
        resolved_target = file_stem_map.get(cleaned)
        if resolved_target and resolved_target != sym["rel_path"]:
            edge = (sym["rel_path"], resolved_target)
            if edge not in seen_edges and len(internal_edges) < 200:
                seen_edges.add(edge)
                internal_edges.append({"from": edge[0], "to": edge[1]})
    return internal_edges


def _detect_duplicates(repo_root: Path, file_rows) -> list[dict]:
    """Finds repeated normalized code blocks of >= _DUP_WINDOW_LINES non-blank lines."""
    window_hits: dict[str, list[dict]] = defaultdict(list)

    for row in file_rows:
        rel_path = row["rel_path"]
        language = row["language"]
        if language in {"JSON", "YAML", "TOML", "Markdown", "reStructuredText", "Text", "SVG"}:
            continue
        file_path = (repo_root / rel_path).resolve()
        if not file_path.is_relative_to(repo_root) or not file_path.is_file():
            continue
        if file_path.stat().st_size > INDEX_MAX_FILE_BYTES:
            continue
        try:
            lines = file_path.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue

        normalized: list[tuple[int, str]] = []
        for idx, raw in enumerate(lines, start=1):
            stripped = re.sub(r"\s+", " ", raw).strip()
            if not stripped or stripped in {"{", "}", "};", ");", "]", ")", "end", "pass"}:
                continue
            normalized.append((idx, stripped))

        if len(normalized) < _DUP_WINDOW_LINES:
            continue

        for i in range(0, len(normalized) - _DUP_WINDOW_LINES + 1):
            block = normalized[i : i + _DUP_WINDOW_LINES]
            text = "\n".join(item[1] for item in block)
            if len(text) < _DUP_MIN_CHARS:
                continue
            window_hits[text].append(
                {
                    "rel_path": rel_path,
                    "line_start": block[0][0],
                    "line_end": block[-1][0],
                }
            )

    duplicates: list[dict] = []
    seen_pairs: set[tuple[str, str]] = set()
    for text, occurrences in sorted(
        window_hits.items(),
        key=lambda item: (len(item[1]), len(item[0])),
        reverse=True,
    ):
        if len(occurrences) < 2:
            continue
        # Deduplicate overlapping windows in the same file
        unique_occ: list[dict] = []
        for occ in occurrences:
            if any(
                u["rel_path"] == occ["rel_path"] and abs(u["line_start"] - occ["line_start"]) < _DUP_WINDOW_LINES
                for u in unique_occ
            ):
                continue
            unique_occ.append(occ)
        if len(unique_occ) < 2:
            continue
        sig = (
            f"{unique_occ[0]['rel_path']}:{unique_occ[0]['line_start'] // 4}",
            f"{unique_occ[1]['rel_path']}:{unique_occ[1]['line_start'] // 4}",
        )
        if sig in seen_pairs:
            continue
        seen_pairs.add(sig)
        duplicates.append(
            {
                "lines": _DUP_WINDOW_LINES,
                "occurrence_count": len(unique_occ),
                "preview": text[:240],
                "occurrences": unique_occ[:6],
            }
        )
        if len(duplicates) >= 20:
            break

    return duplicates


def _redact_match(text: str) -> str:
    stripped = text.strip()
    if len(stripped) > 160:
        return stripped[:157] + "..."
    return stripped


def analyze_repository(owner: str, repo: str) -> dict:
    record = _get_repo_record(owner, repo)
    if not record.get("indexed_at"):
        raise ValueError(
            f"Repository '{record['full_name']}' must be indexed before running analysis."
        )

    repo_root = Path(record["local_path"]).resolve()
    base_resolved = REPOSITORIES_DIR.resolve()
    if not repo_root.is_relative_to(base_resolved) or not is_valid_git_worktree(repo_root):
        raise RuntimeError(
            f"Cloned repository directory for '{record['full_name']}' is missing or invalid."
        )

    with get_connection() as connection:
        file_rows = connection.execute(
            """
            SELECT rel_path, language, size_bytes, line_count
            FROM indexed_files
            WHERE repository_id = ?
            ORDER BY rel_path ASC
            """,
            (record["id"],),
        ).fetchall()
        symbol_rows = connection.execute(
            """
            SELECT rel_path, language, kind, name, line_start, line_end
            FROM indexed_symbols
            WHERE repository_id = ?
            ORDER BY rel_path ASC, line_start ASC
            """,
            (record["id"],),
        ).fetchall()

    indexed_paths = [r["rel_path"] for r in file_rows]
    entry_points = [
        r["rel_path"]
        for r in file_rows
        if Path(r["rel_path"]).name.lower() in _ENTRY_POINT_NAMES
    ][:20]

    # Top-level module/folder breakdown
    folder_counts: Counter[str] = Counter()
    for r in file_rows:
        parts = r["rel_path"].split("/")
        top = parts[0] if len(parts) > 1 else "(root)"
        folder_counts[top] += 1
    modules = [
        {"name": name, "file_count": count}
        for name, count in folder_counts.most_common(20)
    ]

    # Dependencies from manifests
    dependencies = _collect_dependencies(repo_root, indexed_paths)

    # Import graph summary from indexed_symbols
    import_counts: Counter[str] = Counter()
    internal_edges = _build_internal_edges(file_rows, symbol_rows)

    for sym in symbol_rows:
        if sym["kind"] != "import":
            continue
        target = sym["name"].strip()
        if not target:
            continue
        top_pkg = target.split("/")[0].split(".")[0]
        if top_pkg and not top_pkg.startswith("@"):
            import_counts[top_pkg] += 1
        elif target.startswith("@") and "/" in target:
            import_counts["/".join(target.split("/")[:2])] += 1

    top_imports = [
        {"name": name, "count": count}
        for name, count in import_counts.most_common(20)
    ]

    duplicates = _detect_duplicates(repo_root, file_rows)

    # Security & quality scan
    findings: list[dict] = []
    max_findings = 150

    for row in file_rows:
        rel_path = row["rel_path"]
        language = row["language"]
        line_count = int(row["line_count"])

        if line_count >= _LONG_FILE_THRESHOLD and len(findings) < max_findings:
            findings.append(
                {
                    "rule_id": "QUA002",
                    "severity": "low",
                    "category": "quality",
                    "title": f"Large file ({line_count} lines)",
                    "rel_path": rel_path,
                    "line": 1,
                    "snippet": f"{line_count} lines in {rel_path}",
                    "recommendation": "Consider splitting large files into focused, smaller modules.",
                }
            )

        file_path = (repo_root / rel_path).resolve()
        if not file_path.is_relative_to(repo_root) or not file_path.is_file():
            continue
        if file_path.stat().st_size > INDEX_MAX_FILE_BYTES:
            continue

        try:
            lines = file_path.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue

        for idx, line in enumerate(lines, start=1):
            if len(findings) >= max_findings:
                break
            if len(line) > 600:
                continue
            for rule in _SECURITY_RULES:
                allowed_langs = rule.get("languages")
                if allowed_langs and language not in allowed_langs:
                    continue
                if rule["pattern"].search(line):
                    exclude = rule.get("exclude")
                    if exclude and exclude.search(line):
                        continue
                    snippet = (
                        "Possible secret assignment (redacted)"
                        if rule["id"] == "SEC001"
                        else _redact_match(line)
                    )
                    findings.append(
                        {
                            "rule_id": rule["id"],
                            "severity": rule["severity"],
                            "category": rule["category"],
                            "title": rule["title"],
                            "rel_path": rel_path,
                            "line": idx,
                            "snippet": snippet,
                            "recommendation": rule["recommendation"],
                        }
                    )

    # Long function / method check from indexed symbols
    for sym in symbol_rows:
        if len(findings) >= max_findings:
            break
        if sym["kind"] not in {"function", "async_function", "method"}:
            continue
        end = sym["line_end"] or sym["line_start"]
        span = int(end) - int(sym["line_start"]) + 1
        if span >= _LONG_FUNCTION_THRESHOLD:
            findings.append(
                {
                    "rule_id": "QUA003",
                    "severity": "low",
                    "category": "quality",
                    "title": f"Long {sym['kind']} '{sym['name']}' ({span} lines)",
                    "rel_path": sym["rel_path"],
                    "line": int(sym["line_start"]),
                    "snippet": f"{sym['name']} spans lines {sym['line_start']}-{end}",
                    "recommendation": "Break long functions into smaller helper functions for readability and testing.",
                }
            )

    findings.sort(key=lambda f: (_SEVERITY_ORDER.get(f["severity"], 9), f["rel_path"], f["line"]))

    severity_counts = {"high": 0, "medium": 0, "low": 0, "info": 0}
    for f in findings:
        severity_counts[f["severity"]] = severity_counts.get(f["severity"], 0) + 1

    largest_files = [
        {"rel_path": r["rel_path"], "language": r["language"], "line_count": r["line_count"]}
        for r in sorted(file_rows, key=lambda x: int(x["line_count"]), reverse=True)[:10]
    ]

    return {
        "repository": record["full_name"],
        "analyzed_at": datetime.now(timezone.utc).isoformat(),
        "summary": {
            "total_files": len(file_rows),
            "total_symbols": len(symbol_rows),
            "dependency_count": len(dependencies),
            "entry_point_count": len(entry_points),
            "duplicate_count": len(duplicates),
            "total_findings": len(findings),
            "severity_counts": severity_counts,
        },
        "architecture": {
            "languages": json.loads(record["languages_json"]) if record.get("languages_json") else {},
            "modules": modules,
            "entry_points": entry_points,
            "largest_files": largest_files,
            "top_imports": top_imports,
            "internal_edges": internal_edges,
            "all_files": indexed_paths,
        },
        "dependencies": dependencies,
        "duplicates": duplicates,
        "findings": findings,
    }


def generate_ai_analysis_summary(owner: str, repo: str) -> dict:
    report = analyze_repository(owner, repo)
    api_key = validate_gemini_config()
    model_name = _normalize_model_name(GEMINI_CHAT_MODEL)
    url = f"https://generativelanguage.googleapis.com/v1beta/{model_name}:generateContent"

    compact_context = {
        "repository": report["repository"],
        "summary": report["summary"],
        "languages": report["architecture"]["languages"],
        "modules": report["architecture"]["modules"][:12],
        "entry_points": report["architecture"]["entry_points"][:10],
        "largest_files": report["architecture"]["largest_files"][:8],
        "top_imports": report["architecture"]["top_imports"][:12],
        "internal_edges": report["architecture"]["internal_edges"][:20],
        "dependencies": report["dependencies"][:25],
        "top_findings": report["findings"][:20],
    }

    prompt = (
        "You are DevLens AI performing an architectural and security review.\n"
        "Using ONLY the deterministic static analysis JSON below, write a concise, practical review with these sections:\n"
        "1. **Architecture Overview** (what the project appears to be, main layers/modules, entry points)\n"
        "2. **Key Dependencies** (important libraries/frameworks detected)\n"
        "3. **Top Risks & Fixes** (prioritize high/medium findings with exact `file:line` references)\n"
        "4. **Quick Win Improvements** (2–3 concrete maintainability steps)\n\n"
        "Do NOT invent files or findings not present in the JSON.\n\n"
        f"```json\n{json.dumps(compact_context, indent=2)}\n```"
    )

    payload = {
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.2, "maxOutputTokens": 1200},
    }
    data = _post_with_retry(url, payload, api_key, timeout=60.0)
    candidates = data.get("candidates", [])
    if not candidates:
        raise RuntimeError("Gemini did not return an analysis summary.")
    text = "".join(p.get("text", "") for p in candidates[0].get("content", {}).get("parts", [])).strip()
    if not text:
        raise RuntimeError("Gemini returned an empty analysis summary.")

    return {
        "repository": report["repository"],
        "model": GEMINI_CHAT_MODEL,
        "summary_markdown": text,
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }


def analyze_change_impact(owner: str, repo: str, target_path: str) -> dict:
    record = _get_repo_record(owner, repo)
    if not record.get("indexed_at"):
        raise ValueError(
            f"Repository '{record['full_name']}' must be indexed before running impact analysis."
        )

    normalized = target_path.replace("\\", "/").strip()
    with get_connection() as connection:
        file_rows = connection.execute(
            "SELECT rel_path, language, size_bytes, line_count FROM indexed_files WHERE repository_id = ?",
            (record["id"],),
        ).fetchall()
        symbol_rows = connection.execute(
            "SELECT rel_path, language, kind, name, line_start, line_end FROM indexed_symbols WHERE repository_id = ?",
            (record["id"],),
        ).fetchall()

    known_files = {r["rel_path"] for r in file_rows}
    if normalized not in known_files:
        raise FileNotFoundError(f"Indexed file '{normalized}' was not found in '{record['full_name']}'.")

    edges = _build_internal_edges(file_rows, symbol_rows)
    reverse_graph: dict[str, set[str]] = defaultdict(set)
    forward_graph: dict[str, set[str]] = defaultdict(set)
    for edge in edges:
        forward_graph[edge["from"]].add(edge["to"])
        reverse_graph[edge["to"]].add(edge["from"])

    direct_dependents = sorted(reverse_graph.get(normalized, set()))
    direct_dependencies = sorted(forward_graph.get(normalized, set()))

    # BFS for transitive reverse dependents
    visited: set[str] = {normalized}
    queue: deque[tuple[str, int]] = deque((dep, 1) for dep in direct_dependents)
    visited.update(direct_dependents)
    transitive: list[dict] = []

    while queue:
        current, depth = queue.popleft()
        if depth > 1:
            transitive.append({"path": current, "depth": depth})
        for nxt in sorted(reverse_graph.get(current, set())):
            if nxt not in visited:
                visited.add(nxt)
                queue.append((nxt, depth + 1))

    target_symbols = [
        {"kind": s["kind"], "name": s["name"], "line_start": s["line_start"]}
        for s in symbol_rows
        if s["rel_path"] == normalized and s["kind"] != "import"
    ][:30]

    total_impacted = len(direct_dependents) + len(transitive)
    risk = "high" if total_impacted >= 5 else "medium" if total_impacted >= 2 else "low"

    return {
        "repository": record["full_name"],
        "target_file": normalized,
        "risk_level": risk,
        "direct_dependents": direct_dependents,
        "transitive_dependents": transitive,
        "direct_dependencies": direct_dependencies,
        "exported_symbols": target_symbols,
        "total_impacted_files": total_impacted,
    }


def generate_repository_docs(owner: str, repo: str) -> dict:
    report = analyze_repository(owner, repo)
    record = _get_repo_record(owner, repo)
    api_key = validate_gemini_config()
    model_name = _normalize_model_name(GEMINI_CHAT_MODEL)
    url = f"https://generativelanguage.googleapis.com/v1beta/{model_name}:generateContent"

    with get_connection() as connection:
        key_symbols = connection.execute(
            """
            SELECT rel_path, kind, name, signature, line_start
            FROM indexed_symbols
            WHERE repository_id = ? AND kind IN ('class', 'function', 'async_function', 'interface', 'struct')
            ORDER BY rel_path ASC, line_start ASC
            LIMIT 80
            """,
            (record["id"],),
        ).fetchall()

    doc_context = {
        "repository": report["repository"],
        "languages": report["architecture"]["languages"],
        "modules": report["architecture"]["modules"][:15],
        "entry_points": report["architecture"]["entry_points"],
        "dependencies": report["dependencies"][:30],
        "files": report["architecture"]["all_files"][:60],
        "key_symbols": [dict(r) for r in key_symbols],
    }

    prompt = (
        "You are DevLens AI generating technical repository documentation.\n"
        "Using ONLY the repository metadata JSON below, write a clean, well-structured Markdown README/guide containing:\n"
        "1. Title & Overview\n"
        "2. Project Structure (modules & entry points)\n"
        "3. Tech Stack & Dependencies\n"
        "4. Key Modules & Symbols (cite exact file paths)\n"
        "5. Quick Getting Started notes (only state commands implied by the manifest files; mark unknowns as TODO)\n\n"
        "Do NOT invent files, endpoints, or features not supported by the JSON.\n\n"
        f"```json\n{json.dumps(doc_context, indent=2)}\n```"
    )

    payload = {
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.25, "maxOutputTokens": 2048},
    }
    data = _post_with_retry(url, payload, api_key, timeout=60.0)
    candidates = data.get("candidates", [])
    if not candidates:
        raise RuntimeError("Gemini did not return generated documentation.")
    text = "".join(p.get("text", "") for p in candidates[0].get("content", {}).get("parts", [])).strip()
    if not text:
        raise RuntimeError("Gemini returned empty documentation.")

    return {
        "repository": report["repository"],
        "model": GEMINI_CHAT_MODEL,
        "markdown": text,
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }
