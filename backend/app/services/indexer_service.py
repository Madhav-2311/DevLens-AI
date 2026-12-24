import ast
import hashlib
import json
import os
import re
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath

from app.config import (
    INDEX_CHUNK_OVERLAP_LINES,
    INDEX_MAX_CHUNK_CHARS,
    INDEX_MAX_FILE_BYTES,
    INDEX_MAX_FILES,
    REPOSITORIES_DIR,
)
from app.db import get_connection
from app.services.repository_service import is_valid_git_worktree, resolve_repository_path

IGNORED_DIRS = {
    ".git",
    "node_modules",
    "venv",
    ".venv",
    "env",
    "__pycache__",
    ".next",
    ".nuxt",
    "dist",
    "build",
    "out",
    "target",
    "coverage",
    ".cache",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".turbo",
    ".parcel-cache",
    ".gradle",
    ".idea",
    ".vscode",
    "vendor",
    "bower_components",
    "pods",
    "site-packages",
    ".tox",
}

IGNORED_FILENAMES = {
    "package-lock.json",
    "yarn.lock",
    "pnpm-lock.yaml",
    "cargo.lock",
    "poetry.lock",
    "composer.lock",
    "gemfile.lock",
    "uv.lock",
}

IGNORED_SUFFIXES = (
    ".min.js",
    ".min.css",
    ".bundle.js",
    ".map",
    ".pyc",
    ".pyo",
    ".pyd",
    ".so",
    ".dll",
    ".dylib",
    ".exe",
    ".o",
    ".a",
    ".class",
    ".jar",
    ".war",
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".ico",
    ".webp",
    ".bmp",
    ".svgz",
    ".pdf",
    ".zip",
    ".tar",
    ".gz",
    ".bz2",
    ".xz",
    ".7z",
    ".woff",
    ".woff2",
    ".ttf",
    ".otf",
    ".eot",
    ".mp4",
    ".mov",
    ".avi",
    ".mp3",
    ".wav",
    ".flac",
    ".sqlite",
    ".sqlite3",
    ".db",
    ".lockb",
)

EXTENSION_TO_LANGUAGE = {
    ".py": "Python",
    ".pyi": "Python",
    ".ts": "TypeScript",
    ".mts": "TypeScript",
    ".cts": "TypeScript",
    ".tsx": "TSX",
    ".js": "JavaScript",
    ".mjs": "JavaScript",
    ".cjs": "JavaScript",
    ".jsx": "JSX",
    ".json": "JSON",
    ".jsonc": "JSON",
    ".yaml": "YAML",
    ".yml": "YAML",
    ".toml": "TOML",
    ".ini": "INI",
    ".cfg": "Config",
    ".env": "Config",
    ".md": "Markdown",
    ".mdx": "Markdown",
    ".rst": "reStructuredText",
    ".txt": "Text",
    ".html": "HTML",
    ".htm": "HTML",
    ".css": "CSS",
    ".scss": "SCSS",
    ".sass": "Sass",
    ".less": "Less",
    ".svg": "SVG",
    ".xml": "XML",
    ".sql": "SQL",
    ".go": "Go",
    ".rs": "Rust",
    ".java": "Java",
    ".kt": "Kotlin",
    ".kts": "Kotlin",
    ".c": "C",
    ".h": "C",
    ".cpp": "C++",
    ".cc": "C++",
    ".cxx": "C++",
    ".hpp": "C++",
    ".hxx": "C++",
    ".cs": "C#",
    ".rb": "Ruby",
    ".php": "PHP",
    ".sh": "Shell",
    ".bash": "Shell",
    ".zsh": "Shell",
    ".ps1": "PowerShell",
    ".bat": "Batch",
    ".cmd": "Batch",
    ".graphql": "GraphQL",
    ".gql": "GraphQL",
    ".proto": "Protobuf",
    ".vue": "Vue",
    ".svelte": "Svelte",
    ".swift": "Swift",
    ".dart": "Dart",
    ".r": "R",
    ".tf": "Terraform",
    ".hcl": "HCL",
    ".prisma": "Prisma",
}

FILENAME_TO_LANGUAGE = {
    "dockerfile": "Dockerfile",
    "makefile": "Makefile",
    "cmakelists.txt": "CMake",
    "justfile": "Justfile",
    "procfile": "Procfile",
    "gemfile": "Ruby",
    "rakefile": "Ruby",
    "readme": "Markdown",
    "license": "Text",
    ".gitignore": "Config",
    ".dockerignore": "Config",
    ".editorconfig": "Config",
}

_CHUNK_SYMBOL_KINDS = {
    "class",
    "function",
    "async_function",
    "method",
    "interface",
    "type",
    "enum",
    "struct",
    "trait",
    "module",
}


def detect_language(path: Path) -> str | None:
    lower_name = path.name.lower()
    if lower_name in FILENAME_TO_LANGUAGE:
        return FILENAME_TO_LANGUAGE[lower_name]
    if lower_name.startswith("dockerfile."):
        return "Dockerfile"
    ext = path.suffix.lower()
    return EXTENSION_TO_LANGUAGE.get(ext)


def _should_ignore_file(path: Path) -> bool:
    lower_name = path.name.lower()
    if lower_name in IGNORED_FILENAMES:
        return True
    return lower_name.endswith(IGNORED_SUFFIXES)


def _is_binary_bytes(sample: bytes) -> bool:
    return b"\x00" in sample


def _extract_python_symbols(source: str) -> list[dict]:
    symbols: list[dict] = []
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return symbols

    lines = source.splitlines()

    def signature_for(node: ast.AST) -> str:
        start = getattr(node, "lineno", 1) - 1
        if 0 <= start < len(lines):
            return lines[start].strip()[:200]
        return ""

    for node in tree.body:
        if isinstance(node, ast.Import):
            for alias in node.names:
                symbols.append(
                    {
                        "kind": "import",
                        "name": alias.asname or alias.name,
                        "signature": signature_for(node),
                        "line_start": node.lineno,
                        "line_end": getattr(node, "end_lineno", node.lineno),
                    }
                )
        elif isinstance(node, ast.ImportFrom):
            module = node.module or ""
            for alias in node.names:
                imported = f"{module}.{alias.name}" if module else alias.name
                symbols.append(
                    {
                        "kind": "import",
                        "name": imported,
                        "signature": signature_for(node),
                        "line_start": node.lineno,
                        "line_end": getattr(node, "end_lineno", node.lineno),
                    }
                )
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            symbols.append(
                {
                    "kind": "async_function" if isinstance(node, ast.AsyncFunctionDef) else "function",
                    "name": node.name,
                    "signature": signature_for(node),
                    "line_start": node.lineno,
                    "line_end": getattr(node, "end_lineno", node.lineno),
                }
            )
        elif isinstance(node, ast.ClassDef):
            symbols.append(
                {
                    "kind": "class",
                    "name": node.name,
                    "signature": signature_for(node),
                    "line_start": node.lineno,
                    "line_end": getattr(node, "end_lineno", node.lineno),
                }
            )
            for item in node.body:
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    symbols.append(
                        {
                            "kind": "method",
                            "name": f"{node.name}.{item.name}",
                            "signature": signature_for(item),
                            "line_start": item.lineno,
                            "line_end": getattr(item, "end_lineno", item.lineno),
                        }
                    )

    return symbols


_JS_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("import", re.compile(r"^\s*import\s+.*?\s+from\s+['\"]([^'\"]+)['\"]")),
    ("class", re.compile(r"^\s*(?:export\s+(?:default\s+)?)?(?:abstract\s+)?class\s+([A-Za-z_$][\w$]*)")),
    ("interface", re.compile(r"^\s*(?:export\s+)?interface\s+([A-Za-z_$][\w$]*)")),
    ("type", re.compile(r"^\s*(?:export\s+)?type\s+([A-Za-z_$][\w$]*)\s*(?:<[^>]*>)?\s*=")),
    ("enum", re.compile(r"^\s*(?:export\s+)?enum\s+([A-Za-z_$][\w$]*)")),
    ("function", re.compile(r"^\s*(?:export\s+(?:default\s+)?)?(?:async\s+)?function\s*\*?\s*([A-Za-z_$][\w$]*)")),
    (
        "function",
        re.compile(
            r"^\s*(?:export\s+)?const\s+([A-Za-z_$][\w$]*)\s*(?::[^=]+)?=\s*(?:async\s+)?(?:\([^)]*\)|[A-Za-z_$][\w$]*)\s*=>"
        ),
    ),
]

_GO_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("import", re.compile(r'^\s*import\s+"([^"]+)"')),
    ("struct", re.compile(r"^\s*type\s+([A-Za-z_]\w*)\s+struct\b")),
    ("interface", re.compile(r"^\s*type\s+([A-Za-z_]\w*)\s+interface\b")),
    ("type", re.compile(r"^\s*type\s+([A-Za-z_]\w*)\s+(?!struct\b|interface\b)")),
    ("function", re.compile(r"^\s*func\s+(?:\([^)]+\)\s*)?([A-Za-z_]\w*)\s*\(")),
]

_RUST_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("import", re.compile(r"^\s*(?:pub\s+)?use\s+([^;]+);")),
    ("struct", re.compile(r"^\s*(?:pub(?:\([^)]+\))?\s+)?struct\s+([A-Za-z_]\w*)")),
    ("enum", re.compile(r"^\s*(?:pub(?:\([^)]+\))?\s+)?enum\s+([A-Za-z_]\w*)")),
    ("trait", re.compile(r"^\s*(?:pub(?:\([^)]+\))?\s+)?trait\s+([A-Za-z_]\w*)")),
    ("function", re.compile(r"^\s*(?:pub(?:\([^)]+\))?\s+)?(?:async\s+)?fn\s+([A-Za-z_]\w*)")),
]

_JVM_CS_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("import", re.compile(r"^\s*(?:import|using)\s+([^;]+);")),
    ("class", re.compile(r"^\s*(?:(?:public|private|protected|internal|abstract|final|sealed|static|data|open)\s+)*class\s+([A-Za-z_]\w*)")),
    ("interface", re.compile(r"^\s*(?:(?:public|private|protected|internal)\s+)*interface\s+([A-Za-z_]\w*)")),
    ("enum", re.compile(r"^\s*(?:(?:public|private|protected|internal)\s+)*enum\s+([A-Za-z_]\w*)")),
    ("class", re.compile(r"^\s*(?:(?:public|private|protected|internal|sealed)\s+)*record\s+([A-Za-z_]\w*)")),
    ("function", re.compile(r"^\s*(?:fun|def)\s+([A-Za-z_]\w*)\s*\(")),
]

_C_CPP_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("import", re.compile(r'^\s*#include\s+[<"]([^>"]+)[>"]')),
    ("class", re.compile(r"^\s*class\s+([A-Za-z_]\w*)")),
    ("struct", re.compile(r"^\s*(?:typedef\s+)?struct\s+([A-Za-z_]\w*)")),
    ("enum", re.compile(r"^\s*enum\s+(?:class\s+)?([A-Za-z_]\w*)")),
]

_RUBY_PHP_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("module", re.compile(r"^\s*(?:module|namespace)\s+([A-Za-z_\\][\w\\:]*)")),
    ("class", re.compile(r"^\s*(?:abstract\s+|final\s+)?class\s+([A-Za-z_][\w:]*)")),
    ("function", re.compile(r"^\s*(?:(?:public|private|protected|static)\s+)*(?:def|function)\s+([A-Za-z_][\w!?]*)")),
]

_REGEX_PARSERS = {
    "TypeScript": _JS_PATTERNS,
    "TSX": _JS_PATTERNS,
    "JavaScript": _JS_PATTERNS,
    "JSX": _JS_PATTERNS,
    "Go": _GO_PATTERNS,
    "Rust": _RUST_PATTERNS,
    "Java": _JVM_CS_PATTERNS,
    "Kotlin": _JVM_CS_PATTERNS,
    "C#": _JVM_CS_PATTERNS,
    "C": _C_CPP_PATTERNS,
    "C++": _C_CPP_PATTERNS,
    "Ruby": _RUBY_PHP_PATTERNS,
    "PHP": _RUBY_PHP_PATTERNS,
}


def _estimate_block_end(lines: list[str], start_idx: int) -> int:
    """Lightweight brace-depth scan to estimate end line for regex-extracted symbols."""
    depth = 0
    seen_brace = False
    limit = min(len(lines), start_idx + 250)
    for idx in range(start_idx, limit):
        line = lines[idx]
        depth += line.count("{") - line.count("}")
        if "{" in line:
            seen_brace = True
        if seen_brace and depth <= 0:
            return idx + 1
    return min(len(lines), start_idx + 1)


def extract_symbols(language: str, source: str) -> list[dict]:
    if language == "Python":
        return _extract_python_symbols(source)

    patterns = _REGEX_PARSERS.get(language)
    if not patterns:
        return []

    symbols: list[dict] = []
    lines = source.splitlines()
    for idx, line in enumerate(lines):
        if len(line) > 500:
            continue
        for kind, pattern in patterns:
            match = pattern.match(line)
            if match:
                name = match.group(1).strip()
                line_end = idx + 1 if kind == "import" else _estimate_block_end(lines, idx)
                symbols.append(
                    {
                        "kind": kind,
                        "name": name,
                        "signature": line.strip()[:200],
                        "line_start": idx + 1,
                        "line_end": line_end,
                    }
                )
                break
    return symbols


def _split_line_range(
    rel_path: str,
    language: str,
    lines: list[str],
    start_line: int,
    end_line: int,
    symbol_name: str | None,
    symbol_kind: str | None,
) -> list[dict]:
    """Splits a 1-indexed inclusive line range into chunks bounded by INDEX_MAX_CHUNK_CHARS."""
    if not lines or start_line > end_line:
        return []

    max_chars = max(400, INDEX_MAX_CHUNK_CHARS)
    overlap = max(0, INDEX_CHUNK_OVERLAP_LINES)
    chunks: list[dict] = []

    cursor = max(1, start_line)
    last_line = min(len(lines), end_line)

    while cursor <= last_line:
        buffer: list[str] = []
        char_total = 0
        end = cursor - 1

        for line_no in range(cursor, last_line + 1):
            text = lines[line_no - 1]
            added = len(text) + 1
            if buffer and char_total + added > max_chars:
                break
            buffer.append(text[:max_chars] if not buffer and len(text) > max_chars else text)
            char_total += len(buffer[-1]) + 1
            end = line_no

        content = "\n".join(buffer).strip()
        if content:
            chunks.append(
                {
                    "rel_path": rel_path,
                    "language": language,
                    "symbol_name": symbol_name,
                    "symbol_kind": symbol_kind,
                    "line_start": cursor,
                    "line_end": end,
                    "content": content,
                    "char_count": len(content),
                }
            )

        if end >= last_line:
            break
        next_cursor = end - overlap + 1
        cursor = next_cursor if next_cursor > cursor else end + 1

    return chunks


def build_chunks(
    rel_path: str,
    language: str,
    lines: list[str],
    symbols: list[dict],
) -> list[dict]:
    if not lines:
        return []

    code_symbols = [
        s
        for s in symbols
        if s["kind"] in _CHUNK_SYMBOL_KINDS and s.get("line_end") and s["line_end"] >= s["line_start"]
    ]

    if not code_symbols:
        return _split_line_range(rel_path, language, lines, 1, len(lines), None, None)

    chunks: list[dict] = []
    covered_ranges: list[tuple[int, int]] = []

    # Prefer top-level symbols; skip methods whose enclosing class already fits in a single chunk.
    small_class_ranges: list[tuple[int, int]] = []
    for sym in code_symbols:
        if sym["kind"] == "class":
            text = "\n".join(lines[sym["line_start"] - 1 : sym["line_end"]])
            if len(text) <= INDEX_MAX_CHUNK_CHARS:
                small_class_ranges.append((sym["line_start"], sym["line_end"]))

    for sym in code_symbols:
        s_start = sym["line_start"]
        s_end = sym["line_end"]
        if sym["kind"] == "method" and any(cs <= s_start and s_end <= ce for cs, ce in small_class_ranges):
            continue
        chunks.extend(
            _split_line_range(rel_path, language, lines, s_start, s_end, sym["name"], sym["kind"])
        )
        covered_ranges.append((s_start, s_end))

    # Cover remaining top-level lines (imports, module setup, scripts) with window chunks.
    if covered_ranges:
        covered_ranges.sort()
        merged: list[tuple[int, int]] = []
        for s, e in covered_ranges:
            if merged and s <= merged[-1][1] + 1:
                merged[-1] = (merged[-1][0], max(merged[-1][1], e))
            else:
                merged.append((s, e))

        prev_end = 0
        for s, e in merged:
            if s - prev_end > 1:
                chunks.extend(
                    _split_line_range(rel_path, language, lines, prev_end + 1, s - 1, None, None)
                )
            prev_end = e
        if prev_end < len(lines):
            chunks.extend(
                _split_line_range(rel_path, language, lines, prev_end + 1, len(lines), None, None)
            )

    chunks.sort(key=lambda c: (c["line_start"], c["line_end"]))
    return chunks


def _escape_like(term: str) -> str:
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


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


def index_repository(owner: str, repo: str) -> dict:
    record = _get_repo_record(owner, repo)
    repo_root = Path(record["local_path"]).resolve()
    base_resolved = REPOSITORIES_DIR.resolve()

    if not repo_root.is_relative_to(base_resolved) or not is_valid_git_worktree(repo_root):
        raise RuntimeError(
            f"Cloned repository directory for '{record['full_name']}' is missing or invalid."
        )

    files_to_insert: list[tuple] = []
    symbols_by_path: dict[str, list[dict]] = {}
    chunks_by_path: dict[str, list[dict]] = {}
    language_stats: dict[str, dict[str, int | float]] = defaultdict(
        lambda: {"files": 0, "lines": 0, "bytes": 0}
    )
    skipped_files = 0
    truncated = False

    for root, dirs, files in os.walk(repo_root, followlinks=False):
        root_path = Path(root)
        dirs[:] = sorted(
            d
            for d in dirs
            if d.lower() not in IGNORED_DIRS and not (root_path / d).is_symlink()
        )

        for filename in sorted(files):
            if len(files_to_insert) >= INDEX_MAX_FILES:
                truncated = True
                break

            file_path = root_path / filename
            if file_path.is_symlink() or _should_ignore_file(file_path):
                skipped_files += 1
                continue

            language = detect_language(file_path)
            if language is None:
                skipped_files += 1
                continue

            try:
                resolved_file = file_path.resolve()
                if not resolved_file.is_relative_to(repo_root):
                    skipped_files += 1
                    continue
                size_bytes = resolved_file.stat().st_size
                if size_bytes > INDEX_MAX_FILE_BYTES:
                    skipped_files += 1
                    continue
                raw = resolved_file.read_bytes()
            except OSError:
                skipped_files += 1
                continue

            if _is_binary_bytes(raw[:8192]):
                skipped_files += 1
                continue

            source = raw.decode("utf-8", errors="replace")
            lines = source.splitlines()
            line_count = len(lines)
            rel_path = resolved_file.relative_to(repo_root).as_posix()
            digest = hashlib.sha256(raw).hexdigest()

            files_to_insert.append((rel_path, language, size_bytes, line_count, digest))
            symbols = extract_symbols(language, source)
            chunks = build_chunks(rel_path, language, lines, symbols)
            symbols_by_path[rel_path] = symbols
            chunks_by_path[rel_path] = chunks

            stats = language_stats[language]
            stats["files"] += 1
            stats["lines"] += line_count
            stats["bytes"] += size_bytes

        if truncated:
            break

    total_lines = sum(int(s["lines"]) for s in language_stats.values())
    total_bytes = sum(int(s["bytes"]) for s in language_stats.values())
    total_symbols = sum(len(v) for v in symbols_by_path.values())
    total_chunks = sum(len(v) for v in chunks_by_path.values())

    languages_summary: dict[str, dict] = {}
    for lang, stats in sorted(
        language_stats.items(),
        key=lambda item: (int(item[1]["lines"]), int(item[1]["files"])),
        reverse=True,
    ):
        pct = round((int(stats["lines"]) / total_lines) * 100, 1) if total_lines > 0 else 0.0
        languages_summary[lang] = {
            "files": int(stats["files"]),
            "lines": int(stats["lines"]),
            "bytes": int(stats["bytes"]),
            "percent": pct,
        }

    indexed_at = datetime.now(timezone.utc).isoformat()
    repository_id = record["id"]

    with get_connection() as connection:
        connection.execute(
            "DELETE FROM indexed_files WHERE repository_id = ?",
            (repository_id,),
        )

        for rel_path, language, size_bytes, line_count, digest in files_to_insert:
            cursor = connection.execute(
                """
                INSERT INTO indexed_files (
                    repository_id, rel_path, language, size_bytes, line_count, sha256
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                (repository_id, rel_path, language, size_bytes, line_count, digest),
            )
            file_id = cursor.lastrowid

            file_symbols = symbols_by_path[rel_path]
            if file_symbols:
                connection.executemany(
                    """
                    INSERT INTO indexed_symbols (
                        repository_id, file_id, rel_path, language,
                        kind, name, signature, line_start, line_end
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    [
                        (
                            repository_id,
                            file_id,
                            rel_path,
                            language,
                            s["kind"],
                            s["name"],
                            s["signature"],
                            s["line_start"],
                            s["line_end"],
                        )
                        for s in file_symbols
                    ],
                )

            file_chunks = chunks_by_path[rel_path]
            if file_chunks:
                connection.executemany(
                    """
                    INSERT INTO indexed_chunks (
                        repository_id, file_id, rel_path, language,
                        symbol_name, symbol_kind, line_start, line_end,
                        content, char_count
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    [
                        (
                            repository_id,
                            file_id,
                            rel_path,
                            language,
                            c["symbol_name"],
                            c["symbol_kind"],
                            c["line_start"],
                            c["line_end"],
                            c["content"],
                            c["char_count"],
                        )
                        for c in file_chunks
                    ],
                )

        connection.execute(
            """
            UPDATE cloned_repositories
            SET status = 'indexed',
                indexed_at = ?,
                indexed_file_count = ?,
                indexed_symbol_count = ?,
                indexed_chunk_count = ?,
                languages_json = ?,
                last_error = NULL,
                embeddings_indexed_at = NULL,
                embeddings_count = 0,
                embeddings_model = NULL
            WHERE id = ?
            """,
            (
                indexed_at,
                len(files_to_insert),
                total_symbols,
                total_chunks,
                json.dumps(languages_summary),
                repository_id,
            ),
        )

    return {
        "success": True,
        "repository": record["full_name"],
        "status": "indexed",
        "indexed_at": indexed_at,
        "file_count": len(files_to_insert),
        "skipped_files": skipped_files,
        "truncated": truncated,
        "total_lines": total_lines,
        "total_bytes": total_bytes,
        "symbol_count": total_symbols,
        "chunk_count": total_chunks,
        "languages": languages_summary,
    }


def get_repository_overview(owner: str, repo: str) -> dict:
    record = _get_repo_record(owner, repo)
    with get_connection() as connection:
        symbol_counts = connection.execute(
            """
            SELECT kind, COUNT(*) as count
            FROM indexed_symbols
            WHERE repository_id = ?
            GROUP BY kind
            ORDER BY count DESC
            """,
            (record["id"],),
        ).fetchall()
        totals = connection.execute(
            """
            SELECT COALESCE(SUM(line_count), 0) as total_lines,
                   COALESCE(SUM(size_bytes), 0) as total_bytes
            FROM indexed_files
            WHERE repository_id = ?
            """,
            (record["id"],),
        ).fetchone()

    return {
        "repository": record["full_name"],
        "owner": record["owner"],
        "repo": record["repo"],
        "status": record["status"],
        "default_branch": record["default_branch"],
        "commit_sha": record["commit_sha"],
        "repo_url": record["repo_url"],
        "local_path": record["local_path"],
        "cloned_at": record["cloned_at"],
        "indexed_at": record["indexed_at"],
        "total_repo_files": record["file_count"],
        "total_repo_bytes": record["total_bytes"],
        "indexed_file_count": record["indexed_file_count"],
        "indexed_symbol_count": record["indexed_symbol_count"],
        "indexed_chunk_count": record["indexed_chunk_count"],
        "indexed_total_lines": totals["total_lines"],
        "indexed_total_bytes": totals["total_bytes"],
        "languages": json.loads(record["languages_json"]) if record["languages_json"] else {},
        "symbol_counts": {row["kind"]: row["count"] for row in symbol_counts},
    }


def get_repository_tree(owner: str, repo: str) -> dict:
    record = _get_repo_record(owner, repo)
    with get_connection() as connection:
        rows = connection.execute(
            """
            SELECT rel_path, language, size_bytes, line_count
            FROM indexed_files
            WHERE repository_id = ?
            ORDER BY rel_path ASC
            """,
            (record["id"],),
        ).fetchall()

    root: dict = {"name": record["repo"], "path": "", "type": "dir", "children": []}
    dir_map: dict[str, dict] = {"": root}

    for row in rows:
        parts = row["rel_path"].split("/")
        parent_key = ""
        for idx, part in enumerate(parts):
            current_key = f"{parent_key}/{part}" if parent_key else part
            is_file = idx == len(parts) - 1
            if is_file:
                dir_map[parent_key]["children"].append(
                    {
                        "name": part,
                        "path": current_key,
                        "type": "file",
                        "language": row["language"],
                        "size_bytes": row["size_bytes"],
                        "line_count": row["line_count"],
                    }
                )
            else:
                if current_key not in dir_map:
                    node = {"name": part, "path": current_key, "type": "dir", "children": []}
                    dir_map[current_key] = node
                    dir_map[parent_key]["children"].append(node)
            parent_key = current_key

    def sort_node(node: dict) -> None:
        if "children" in node:
            node["children"].sort(key=lambda item: (0 if item["type"] == "dir" else 1, item["name"].lower()))
            for child in node["children"]:
                sort_node(child)

    sort_node(root)
    return {
        "repository": record["full_name"],
        "file_count": len(rows),
        "tree": root["children"],
    }


def read_repository_file(owner: str, repo: str, rel_path: str) -> dict:
    record = _get_repo_record(owner, repo)
    normalized = rel_path.replace("\\", "/").strip()
    if not normalized or normalized.startswith("/") or ":" in normalized:
        raise ValueError("Invalid relative file path.")

    posix = PurePosixPath(normalized)
    if ".." in posix.parts or ".git" in [p.lower() for p in posix.parts]:
        raise ValueError("Path escapes repository or targets .git metadata.")

    repo_root = Path(record["local_path"]).resolve()
    walk_path = repo_root
    for part in posix.parts:
        walk_path = walk_path / part
        if walk_path.is_symlink():
            raise ValueError("Reading symlinks is not allowed.")

    candidate = walk_path.resolve()
    if not candidate.is_relative_to(repo_root):
        raise ValueError("File path escapes repository directory.")

    if not candidate.exists() or not candidate.is_file():
        raise FileNotFoundError(f"File '{normalized}' was not found.")

    size_bytes = candidate.stat().st_size
    if size_bytes > INDEX_MAX_FILE_BYTES:
        raise ValueError(
            f"File exceeds maximum viewable size ({INDEX_MAX_FILE_BYTES} bytes)."
        )

    raw = candidate.read_bytes()
    if _is_binary_bytes(raw[:8192]):
        raise ValueError("Binary files cannot be displayed as text.")

    content = raw.decode("utf-8", errors="replace")
    language = detect_language(candidate) or "Text"

    with get_connection() as connection:
        symbol_rows = connection.execute(
            """
            SELECT kind, name, signature, line_start, line_end
            FROM indexed_symbols
            WHERE repository_id = ? AND rel_path = ?
            ORDER BY line_start ASC
            """,
            (record["id"], posix.as_posix()),
        ).fetchall()

    return {
        "repository": record["full_name"],
        "path": posix.as_posix(),
        "language": language,
        "size_bytes": size_bytes,
        "line_count": len(content.splitlines()),
        "content": content,
        "symbols": [dict(row) for row in symbol_rows],
    }


def search_symbols(
    owner: str,
    repo: str,
    query: str = "",
    kind: str | None = None,
    limit: int = 50,
) -> dict:
    record = _get_repo_record(owner, repo)
    clamped_limit = max(1, min(limit, 200))
    clauses = ["repository_id = ?"]
    params: list = [record["id"]]

    cleaned_query = query.strip()
    if cleaned_query:
        escaped = f"%{_escape_like(cleaned_query)}%"
        clauses.append("(name LIKE ? ESCAPE '\\' OR signature LIKE ? ESCAPE '\\')")
        params.extend([escaped, escaped])

    if kind and kind.strip():
        clauses.append("kind = ?")
        params.append(kind.strip())

    where_sql = " AND ".join(clauses)
    sql = f"""
        SELECT rel_path, language, kind, name, signature, line_start, line_end
        FROM indexed_symbols
        WHERE {where_sql}
        ORDER BY
            CASE WHEN lower(name) = lower(?) THEN 0
                 WHEN lower(name) LIKE lower(?) ESCAPE '\\' THEN 1
                 ELSE 2 END,
            name ASC,
            line_start ASC
        LIMIT ?
    """
    prefix_like = f"{_escape_like(cleaned_query)}%" if cleaned_query else "%"
    with get_connection() as connection:
        rows = connection.execute(
            sql,
            (*params, cleaned_query, prefix_like, clamped_limit),
        ).fetchall()

    return {
        "repository": record["full_name"],
        "query": cleaned_query,
        "kind": kind,
        "count": len(rows),
        "symbols": [dict(row) for row in rows],
    }


def search_chunks(
    owner: str,
    repo: str,
    query: str,
    limit: int = 20,
) -> dict:
    record = _get_repo_record(owner, repo)
    cleaned_query = query.strip()
    if not cleaned_query:
        return {
            "repository": record["full_name"],
            "mode": "keyword",
            "query": "",
            "count": 0,
            "results": [],
        }

    clamped_limit = max(1, min(limit, 100))
    like_pattern = f"%{_escape_like(cleaned_query)}%"

    with get_connection() as connection:
        rows = connection.execute(
            """
            SELECT rel_path, language, symbol_name, symbol_kind,
                   line_start, line_end, content, char_count
            FROM indexed_chunks
            WHERE repository_id = ?
              AND (
                content LIKE ? ESCAPE '\\'
                OR rel_path LIKE ? ESCAPE '\\'
                OR COALESCE(symbol_name, '') LIKE ? ESCAPE '\\'
              )
            ORDER BY
                CASE WHEN lower(COALESCE(symbol_name, '')) LIKE lower(?) ESCAPE '\\' THEN 0
                     WHEN lower(rel_path) LIKE lower(?) ESCAPE '\\' THEN 1
                     ELSE 2 END,
                rel_path ASC,
                line_start ASC
            LIMIT ?
            """,
            (
                record["id"],
                like_pattern,
                like_pattern,
                like_pattern,
                like_pattern,
                like_pattern,
                clamped_limit,
            ),
        ).fetchall()

    return {
        "repository": record["full_name"],
        "mode": "keyword",
        "query": cleaned_query,
        "count": len(rows),
        "results": [dict(row) for row in rows],
    }
