import json
import logging
import os
import re
import shutil
import stat
import subprocess
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

from app.config import (
    CLONE_RENAME_BASE_DELAY,
    CLONE_RENAME_MAX_ATTEMPTS,
    CLONE_TIMEOUT_SECONDS,
    REPOSITORIES_DIR,
)
from app.db import get_connection

logger = logging.getLogger(__name__)

_STAGING_DIR_NAME = ".staging"
_WINDOWS_RESERVED_NAMES = {
    "CON",
    "PRN",
    "AUX",
    "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
}

_locks_guard = threading.Lock()
_repo_locks: dict[str, threading.Lock] = {}


def _get_repo_lock(owner: str, repo: str) -> threading.Lock:
    key = f"{owner.lower()}/{repo.lower()}"
    with _locks_guard:
        lock = _repo_locks.get(key)
        if lock is None:
            lock = threading.Lock()
            _repo_locks[key] = lock
        return lock


def validate_repository_name(value: str) -> bool:
    if not value or len(value) > 100 or value in {".", ".."}:
        return False

    if value.endswith(".") or value.endswith(" "):
        return False

    if not re.fullmatch(r"[A-Za-z0-9_.-]+", value):
        return False

    stem = value.split(".", 1)[0].upper()
    if stem in _WINDOWS_RESERVED_NAMES:
        return False

    return True


def resolve_repository_path(owner: str, repo: str) -> Path:
    if not validate_repository_name(owner):
        raise ValueError("Invalid GitHub username.")

    if not validate_repository_name(repo):
        raise ValueError("Invalid repository name.")

    base_resolved = REPOSITORIES_DIR.resolve()
    candidate = (base_resolved / owner / repo).resolve()

    if not candidate.is_relative_to(base_resolved) or candidate == base_resolved:
        raise ValueError("Resolved repository path escapes storage directory.")

    if candidate.parent == base_resolved:
        raise ValueError("Invalid repository path structure.")

    return candidate


def _make_writable_and_retry(func, path, exc) -> None:
    """onexc handler for shutil.rmtree: clears Windows read-only bits left by Git packfiles."""
    if not isinstance(exc, PermissionError):
        raise exc

    target = Path(path)
    try:
        if target.parent.exists():
            os.chmod(target.parent, os.stat(target.parent).st_mode | stat.S_IWRITE | stat.S_IEXEC)
    except OSError:
        pass

    try:
        os.chmod(target, stat.S_IWRITE | stat.S_IREAD | (stat.S_IEXEC if target.is_dir() else 0))
    except OSError:
        pass

    func(path)


def safe_rmtree(path: Path, retries: int = 4, base_delay: float = 0.25) -> bool:
    """Removes a directory tree reliably on Windows, including read-only .git/objects/pack files."""
    if not path.exists():
        return True

    last_error: Exception | None = None
    for attempt in range(retries):
        try:
            shutil.rmtree(path, onexc=_make_writable_and_retry)
            return True
        except PermissionError as error:
            last_error = error
            if attempt < retries - 1:
                delay = min(base_delay * (2**attempt), 2.0)
                logger.warning(
                    "safe_rmtree hit PermissionError on %s (attempt %d/%d); retrying in %.2fs",
                    path,
                    attempt + 1,
                    retries,
                    delay,
                )
                time.sleep(delay)
        except FileNotFoundError:
            return True
        except OSError as error:
            last_error = error
            break

    logger.error("Failed to remove directory %s: %s", path, last_error)
    return False


def _atomic_move_directory(src: Path, dst: Path) -> None:
    """Moves a directory on Windows with bounded retry/backoff for transient WinError 5/32 locks."""
    if dst.exists():
        raise FileExistsError(f"Destination already exists: {dst}")

    last_error: PermissionError | None = None
    for attempt in range(CLONE_RENAME_MAX_ATTEMPTS):
        try:
            src.rename(dst)
            return
        except PermissionError as error:
            winerror = getattr(error, "winerror", None)
            # WinError 5 (ACCESS_DENIED) and 32 (SHARING_VIOLATION) are common transiently on Windows
            # when Defender, Search Indexer, or a watcher briefly scans newly cloned Git packfiles.
            if os.name == "nt" and winerror not in (5, 32, None):
                raise RuntimeError(
                    f"Unable to move cloned repository from '{src}' to '{dst}': {error}"
                ) from error

            last_error = error
            if attempt < CLONE_RENAME_MAX_ATTEMPTS - 1:
                delay = min(CLONE_RENAME_BASE_DELAY * (2**attempt), 2.0)
                logger.warning(
                    "Rename %s -> %s hit PermissionError (winerror=%s, attempt %d/%d); retrying in %.2fs",
                    src,
                    dst,
                    winerror,
                    attempt + 1,
                    CLONE_RENAME_MAX_ATTEMPTS,
                    delay,
                )
                time.sleep(delay)

    raise RuntimeError(
        f"Windows denied moving the cloned repository into place after "
        f"{CLONE_RENAME_MAX_ATTEMPTS} attempts ({src} -> {dst}): {last_error}. "
        "This typically happens when antivirus, file indexing, or another process holds a handle "
        "inside backend/cloned_repositories."
    ) from last_error


def _git_env() -> dict[str, str]:
    env = os.environ.copy()
    env["GIT_TERMINAL_PROMPT"] = "0"
    env["GIT_LFS_SKIP_SMUDGE"] = "1"
    env["GCM_INTERACTIVE"] = "never"
    return env


def is_valid_git_worktree(path: Path) -> bool:
    if not path.is_dir():
        return False

    try:
        result = subprocess.run(
            ["git", "-C", str(path), "rev-parse", "--is-inside-work-tree"],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
            env=_git_env(),
        )
        return result.returncode == 0 and result.stdout.strip().lower() == "true"
    except (OSError, subprocess.SubprocessError):
        return False


def _read_git_info(path: Path) -> tuple[str | None, str | None]:
    commit_sha: str | None = None
    branch: str | None = None
    env = _git_env()

    try:
        sha_proc = subprocess.run(
            ["git", "-C", str(path), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
            env=env,
        )
        if sha_proc.returncode == 0:
            commit_sha = sha_proc.stdout.strip() or None

        branch_proc = subprocess.run(
            ["git", "-C", str(path), "rev-parse", "--abbrev-ref", "HEAD"],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
            env=env,
        )
        if branch_proc.returncode == 0:
            branch_val = branch_proc.stdout.strip()
            branch = branch_val if branch_val and branch_val != "HEAD" else None
    except (OSError, subprocess.SubprocessError):
        pass

    return commit_sha, branch


def _measure_worktree(path: Path) -> tuple[int, int]:
    file_count = 0
    total_bytes = 0
    for root, dirs, files in os.walk(path, followlinks=False):
        dirs[:] = [d for d in dirs if d != ".git" and not (Path(root) / d).is_symlink()]
        for filename in files:
            file_path = Path(root) / filename
            if file_path.is_symlink():
                continue
            try:
                total_bytes += file_path.stat().st_size
                file_count += 1
            except OSError:
                continue
    return file_count, total_bytes


def _remove_if_empty(directory: Path) -> None:
    try:
        if directory.exists() and not any(directory.iterdir()):
            directory.rmdir()
    except OSError:
        pass


def _upsert_cloned_repo(
    *,
    owner: str,
    repo: str,
    local_path: Path,
    default_branch: str | None,
    commit_sha: str | None,
    repo_url: str,
    is_private: bool,
    file_count: int,
    total_bytes: int,
    cloned_at: str,
    reset_index: bool,
) -> dict:
    full_name = f"{owner}/{repo}"
    with get_connection() as connection:
        existing = connection.execute(
            "SELECT id, indexed_at, indexed_file_count, indexed_symbol_count, indexed_chunk_count, languages_json "
            "FROM cloned_repositories WHERE full_name = ?",
            (full_name,),
        ).fetchone()

        if existing is None:
            connection.execute(
                """
                INSERT INTO cloned_repositories (
                    owner, repo, full_name, local_path, default_branch, commit_sha,
                    repo_url, is_private, file_count, total_bytes, status, cloned_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'cloned', ?)
                """,
                (
                    owner,
                    repo,
                    full_name,
                    str(local_path),
                    default_branch,
                    commit_sha,
                    repo_url,
                    int(is_private),
                    file_count,
                    total_bytes,
                    cloned_at,
                ),
            )
            return {
                "indexed_at": None,
                "indexed_file_count": 0,
                "indexed_symbol_count": 0,
                "indexed_chunk_count": 0,
                "languages": {},
            }

        if reset_index:
            connection.execute(
                "DELETE FROM indexed_files WHERE repository_id = ?",
                (existing["id"],),
            )
            connection.execute(
                """
                UPDATE cloned_repositories
                SET owner = ?, repo = ?, full_name = ?, local_path = ?,
                    default_branch = ?, commit_sha = ?, repo_url = ?,
                    is_private = ?, file_count = ?, total_bytes = ?,
                    status = 'cloned', cloned_at = ?,
                    indexed_at = NULL, indexed_file_count = 0,
                    indexed_symbol_count = 0, indexed_chunk_count = 0,
                    languages_json = NULL, last_error = NULL,
                    embeddings_indexed_at = NULL, embeddings_count = 0,
                    embeddings_model = NULL
                WHERE id = ?
                """,
                (
                    owner,
                    repo,
                    full_name,
                    str(local_path),
                    default_branch,
                    commit_sha,
                    repo_url,
                    int(is_private),
                    file_count,
                    total_bytes,
                    cloned_at,
                    existing["id"],
                ),
            )
            return {
                "indexed_at": None,
                "indexed_file_count": 0,
                "indexed_symbol_count": 0,
                "indexed_chunk_count": 0,
                "languages": {},
            }

        return {
            "indexed_at": existing["indexed_at"],
            "indexed_file_count": existing["indexed_file_count"],
            "indexed_symbol_count": existing["indexed_symbol_count"],
            "indexed_chunk_count": existing["indexed_chunk_count"],
            "languages": json.loads(existing["languages_json"]) if existing["languages_json"] else {},
        }


def cleanup_stale_staging_dirs() -> int:
    """Sweeps orphaned temporary clone directories left under cloned_repositories/.staging."""
    staging_root = REPOSITORIES_DIR / _STAGING_DIR_NAME
    if not staging_root.exists():
        return 0

    removed = 0
    for child in list(staging_root.iterdir()):
        if child.is_dir() and safe_rmtree(child):
            removed += 1
    _remove_if_empty(staging_root)
    return removed


def clone_repository(
    owner: str,
    repo: str,
    *,
    reclone: bool = False,
    repo_url: str | None = None,
    is_private: bool = False,
    default_branch: str | None = None,
) -> dict:
    repository_path = resolve_repository_path(owner, repo)
    lock = _get_repo_lock(owner, repo)

    with lock:
        REPOSITORIES_DIR.mkdir(parents=True, exist_ok=True)
        staging_root = REPOSITORIES_DIR / _STAGING_DIR_NAME
        staging_root.mkdir(parents=True, exist_ok=True)

        if repository_path.exists() and not reclone:
            raise FileExistsError(
                f"Repository '{owner}/{repo}' is already cloned. Set reclone=true to replace it."
            )

        staging_path: Path | None = None
        backup_path: Path | None = None
        use_staging = reclone and repository_path.exists()
        parent_existed = repository_path.parent.exists()
        clone_target = (
            (staging_root / f"clone_{uuid.uuid4().hex}") if use_staging else repository_path
        )
        if use_staging:
            staging_path = clone_target
        else:
            repository_path.parent.mkdir(parents=True, exist_ok=True)

        clone_url = f"https://github.com/{owner}/{repo}.git"
        resolved_repo_url = repo_url or f"https://github.com/{owner}/{repo}"
        committed = False

        try:
            subprocess.run(
                [
                    "git",
                    "-c",
                    "core.longpaths=true",
                    "clone",
                    "--depth",
                    "1",
                    "--single-branch",
                    "--no-tags",
                    "--",
                    clone_url,
                    str(clone_target),
                ],
                capture_output=True,
                text=True,
                timeout=CLONE_TIMEOUT_SECONDS,
                check=True,
                env=_git_env(),
            )

            if not is_valid_git_worktree(clone_target):
                raise RuntimeError("Cloned directory failed Git work-tree verification.")

            if use_staging:
                assert staging_path is not None
                backup_path = staging_root / f"backup_{uuid.uuid4().hex}"
                _atomic_move_directory(repository_path, backup_path)
                try:
                    _atomic_move_directory(staging_path, repository_path)
                except Exception:
                    if backup_path.exists() and not repository_path.exists():
                        try:
                            _atomic_move_directory(backup_path, repository_path)
                            backup_path = None
                        except Exception as rollback_error:
                            logger.error("Rollback failed for %s: %s", repository_path, rollback_error)
                    raise
                if not is_valid_git_worktree(repository_path):
                    raise RuntimeError("Moved repository failed final Git work-tree verification.")

            committed = True
            commit_sha, branch = _read_git_info(repository_path)
            file_count, total_bytes = _measure_worktree(repository_path)
            cloned_at = datetime.now(timezone.utc).isoformat()

            _upsert_cloned_repo(
                owner=owner,
                repo=repo,
                local_path=repository_path,
                default_branch=branch or default_branch,
                commit_sha=commit_sha,
                repo_url=resolved_repo_url,
                is_private=is_private,
                file_count=file_count,
                total_bytes=total_bytes,
                cloned_at=cloned_at,
                reset_index=True,
            )

            return {
                "success": True,
                "repository": f"{owner}/{repo}",
                "owner": owner,
                "repo": repo,
                "local_path": str(repository_path),
                "branch": branch or default_branch,
                "commit_sha": commit_sha,
                "file_count": file_count,
                "total_bytes": total_bytes,
                "status": "cloned",
                "cloned_at": cloned_at,
                "message": (
                    "Repository re-cloned successfully."
                    if reclone
                    else "Repository cloned successfully."
                ),
            }

        except subprocess.TimeoutExpired as error:
            raise RuntimeError(
                f"Repository cloning timed out after {CLONE_TIMEOUT_SECONDS} seconds."
            ) from error

        except subprocess.CalledProcessError as error:
            details = (error.stderr or error.stdout or "").strip()
            raise RuntimeError(
                f"Git cloning failed: {details or 'Unknown Git error'}"
            ) from error

        except FileNotFoundError as error:
            raise RuntimeError("Git executable was not found on PATH.") from error

        finally:
            if staging_path is not None and staging_path.exists():
                safe_rmtree(staging_path)
            if not committed and not use_staging and repository_path.exists():
                safe_rmtree(repository_path)
            if backup_path is not None and backup_path.exists():
                safe_rmtree(backup_path)
            if not parent_existed:
                _remove_if_empty(repository_path.parent)
            _remove_if_empty(staging_root)


def _format_repo_row(row) -> dict:
    local_path = Path(row["local_path"])
    exists = local_path.is_dir()
    valid_worktree = exists and is_valid_git_worktree(local_path)
    return {
        "id": row["id"],
        "owner": row["owner"],
        "repo": row["repo"],
        "full_name": row["full_name"],
        "local_path": row["local_path"],
        "default_branch": row["default_branch"],
        "commit_sha": row["commit_sha"],
        "repo_url": row["repo_url"],
        "private": bool(row["is_private"]),
        "file_count": row["file_count"],
        "total_bytes": row["total_bytes"],
        "status": row["status"] if valid_worktree else "missing",
        "valid_worktree": valid_worktree,
        "cloned_at": row["cloned_at"],
        "indexed_at": row["indexed_at"],
        "indexed_file_count": row["indexed_file_count"],
        "indexed_symbol_count": row["indexed_symbol_count"],
        "indexed_chunk_count": row["indexed_chunk_count"],
        "languages": json.loads(row["languages_json"]) if row["languages_json"] else {},
        "last_error": row["last_error"],
    }


def list_cloned_repositories() -> list[dict]:
    with get_connection() as connection:
        rows = connection.execute(
            "SELECT * FROM cloned_repositories ORDER BY cloned_at DESC"
        ).fetchall()
    return [_format_repo_row(row) for row in rows]


def get_cloned_repository(owner: str, repo: str) -> dict | None:
    resolve_repository_path(owner, repo)
    full_name = f"{owner}/{repo}"
    with get_connection() as connection:
        row = connection.execute(
            "SELECT * FROM cloned_repositories WHERE full_name = ?",
            (full_name,),
        ).fetchone()
    if row is None:
        return None
    return _format_repo_row(row)


def delete_cloned_repository(owner: str, repo: str) -> dict:
    repository_path = resolve_repository_path(owner, repo)
    lock = _get_repo_lock(owner, repo)
    full_name = f"{owner}/{repo}"

    with lock:
        with get_connection() as connection:
            existing = connection.execute(
                "SELECT id, local_path FROM cloned_repositories WHERE full_name = ?",
                (full_name,),
            ).fetchone()

        if existing is None and not repository_path.exists():
            raise FileNotFoundError(f"Repository '{full_name}' is not cloned.")

        target_path = Path(existing["local_path"]) if existing else repository_path
        base_resolved = REPOSITORIES_DIR.resolve()
        if not target_path.resolve().is_relative_to(base_resolved):
            raise ValueError("Stored repository path escapes storage directory.")

        if target_path.exists() and not safe_rmtree(target_path):
            raise RuntimeError(f"Failed to remove repository directory '{target_path}'.")

        _remove_if_empty(target_path.parent)

        with get_connection() as connection:
            connection.execute(
                "DELETE FROM cloned_repositories WHERE full_name = ?",
                (full_name,),
            )

        if existing is not None:
            try:
                from app.services.rag_service import delete_repository_embeddings

                delete_repository_embeddings(int(existing["id"]))
            except Exception:
                pass

        return {
            "success": True,
            "repository": full_name,
            "message": "Repository deleted successfully.",
        }
