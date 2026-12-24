import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager

from app.config import DATABASE_PATH


@contextmanager
def get_connection() -> Iterator[sqlite3.Connection]:
    DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(DATABASE_PATH, timeout=10.0)
    connection.row_factory = sqlite3.Row
    try:
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA busy_timeout = 5000")
        connection.execute("PRAGMA journal_mode = WAL")
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def initialize_database() -> None:
    with get_connection() as connection:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS oauth_sessions (
                session_id TEXT PRIMARY KEY,
                access_token TEXT NOT NULL,
                github_login TEXT NOT NULL
            )
            """
        )

        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS cloned_repositories (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                owner TEXT NOT NULL,
                repo TEXT NOT NULL,
                full_name TEXT NOT NULL COLLATE NOCASE UNIQUE,
                local_path TEXT NOT NULL,
                default_branch TEXT,
                commit_sha TEXT,
                repo_url TEXT,
                is_private INTEGER NOT NULL DEFAULT 0,
                file_count INTEGER NOT NULL DEFAULT 0,
                total_bytes INTEGER NOT NULL DEFAULT 0,
                status TEXT NOT NULL DEFAULT 'cloned',
                cloned_at TEXT NOT NULL,
                indexed_at TEXT,
                indexed_file_count INTEGER NOT NULL DEFAULT 0,
                indexed_symbol_count INTEGER NOT NULL DEFAULT 0,
                indexed_chunk_count INTEGER NOT NULL DEFAULT 0,
                languages_json TEXT,
                last_error TEXT,
                embeddings_indexed_at TEXT,
                embeddings_count INTEGER NOT NULL DEFAULT 0,
                embeddings_model TEXT
            )
            """
        )

        # Idempotent schema upgrades for existing devlens.db files.
        existing_cols = {
            row["name"]
            for row in connection.execute("PRAGMA table_info(cloned_repositories)").fetchall()
        }
        migrations = [
            ("embeddings_indexed_at", "TEXT"),
            ("embeddings_count", "INTEGER NOT NULL DEFAULT 0"),
            ("embeddings_model", "TEXT"),
        ]
        for col_name, col_type in migrations:
            if col_name not in existing_cols:
                connection.execute(
                    f"ALTER TABLE cloned_repositories ADD COLUMN {col_name} {col_type}"
                )

        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS indexed_files (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                repository_id INTEGER NOT NULL,
                rel_path TEXT NOT NULL,
                language TEXT NOT NULL,
                size_bytes INTEGER NOT NULL,
                line_count INTEGER NOT NULL,
                sha256 TEXT NOT NULL,
                UNIQUE(repository_id, rel_path),
                FOREIGN KEY(repository_id) REFERENCES cloned_repositories(id) ON DELETE CASCADE
            )
            """
        )

        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS indexed_symbols (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                repository_id INTEGER NOT NULL,
                file_id INTEGER NOT NULL,
                rel_path TEXT NOT NULL,
                language TEXT NOT NULL,
                kind TEXT NOT NULL,
                name TEXT NOT NULL,
                signature TEXT,
                line_start INTEGER NOT NULL,
                line_end INTEGER,
                FOREIGN KEY(repository_id) REFERENCES cloned_repositories(id) ON DELETE CASCADE,
                FOREIGN KEY(file_id) REFERENCES indexed_files(id) ON DELETE CASCADE
            )
            """
        )

        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS indexed_chunks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                repository_id INTEGER NOT NULL,
                file_id INTEGER NOT NULL,
                rel_path TEXT NOT NULL,
                language TEXT NOT NULL,
                symbol_name TEXT,
                symbol_kind TEXT,
                line_start INTEGER NOT NULL,
                line_end INTEGER NOT NULL,
                content TEXT NOT NULL,
                char_count INTEGER NOT NULL,
                FOREIGN KEY(repository_id) REFERENCES cloned_repositories(id) ON DELETE CASCADE,
                FOREIGN KEY(file_id) REFERENCES indexed_files(id) ON DELETE CASCADE
            )
            """
        )

        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_files_repo ON indexed_files(repository_id)"
        )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_symbols_repo_name ON indexed_symbols(repository_id, name)"
        )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_symbols_repo_kind ON indexed_symbols(repository_id, kind)"
        )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_chunks_repo_path ON indexed_chunks(repository_id, rel_path)"
        )

        # Encrypt any existing plaintext OAuth access tokens at rest.
        from app.security import encrypt_token, is_encrypted_token

        rows = connection.execute(
            "SELECT session_id, access_token FROM oauth_sessions"
        ).fetchall()
        for row in rows:
            token = row["access_token"]
            if token and not is_encrypted_token(token):
                connection.execute(
                    "UPDATE oauth_sessions SET access_token = ? WHERE session_id = ?",
                    (encrypt_token(token), row["session_id"]),
                )
