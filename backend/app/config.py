import os
from pathlib import Path

from dotenv import load_dotenv

# Resolve backend root directory regardless of current working directory.
BASE_DIR = Path(__file__).resolve().parents[1]
ENV_FILE = BASE_DIR / ".env"

load_dotenv(ENV_FILE)

# Storage paths (always absolute, anchored to backend/).
DATABASE_PATH = Path(
    os.getenv("DATABASE_PATH", str(BASE_DIR / "devlens.db"))
).resolve()
REPOSITORIES_DIR = Path(
    os.getenv("CLONED_REPOSITORIES_DIR", str(BASE_DIR / "cloned_repositories"))
).resolve()
CHROMA_PERSIST_DIR = Path(
    os.getenv("CHROMA_PERSIST_DIR", str(BASE_DIR / "chroma_db"))
).resolve()

# GitHub OAuth & frontend settings.
GITHUB_CLIENT_ID = os.getenv("GITHUB_CLIENT_ID")
GITHUB_CLIENT_SECRET = os.getenv("GITHUB_CLIENT_SECRET")
GITHUB_REDIRECT_URI = os.getenv("GITHUB_REDIRECT_URI")
FRONTEND_URL = os.getenv("FRONTEND_URL", "http://localhost:3000").rstrip("/")
SECRET_KEY = os.getenv("SECRET_KEY")
# Optional dedicated Fernet key for encrypting stored OAuth access tokens.
# Falls back to a SHA-256 key derived from SECRET_KEY when unset.
TOKEN_ENCRYPTION_KEY = os.getenv("TOKEN_ENCRYPTION_KEY")

# Cookie & security settings.
COOKIE_SECURE = os.getenv("COOKIE_SECURE", "false").lower() == "true"
_raw_samesite = os.getenv("COOKIE_SAMESITE", "lax").lower()
COOKIE_SAMESITE = _raw_samesite if _raw_samesite in {"lax", "strict", "none"} else "lax"
# Keep interactive Swagger/ReDoc/OpenAPI disabled unless explicitly opted in.
ENABLE_API_DOCS = os.getenv("ENABLE_API_DOCS", "false").lower() == "true"

# Clone safeguards.
CLONE_TIMEOUT_SECONDS = int(os.getenv("CLONE_TIMEOUT_SECONDS", "300"))
CLONE_MAX_SIZE_MB = int(os.getenv("CLONE_MAX_SIZE_MB", "500"))
CLONE_RENAME_MAX_ATTEMPTS = int(os.getenv("CLONE_RENAME_MAX_ATTEMPTS", "8"))
CLONE_RENAME_BASE_DELAY = float(os.getenv("CLONE_RENAME_BASE_DELAY", "0.25"))

# Codebase indexing safeguards.
INDEX_MAX_FILE_BYTES = int(os.getenv("INDEX_MAX_FILE_BYTES", str(1_000_000)))
INDEX_MAX_FILES = int(os.getenv("INDEX_MAX_FILES", "5000"))
INDEX_MAX_CHUNK_CHARS = int(os.getenv("INDEX_MAX_CHUNK_CHARS", "2000"))
INDEX_CHUNK_OVERLAP_LINES = int(os.getenv("INDEX_CHUNK_OVERLAP_LINES", "5"))

# Gemini AI & RAG settings.
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
GEMINI_CHAT_MODEL = os.getenv("GEMINI_CHAT_MODEL", "gemini-3.5-flash-lite")
GEMINI_EMBEDDING_MODEL = os.getenv("GEMINI_EMBEDDING_MODEL", "gemini-embedding-001")
GEMINI_EMBED_BATCH_SIZE = int(os.getenv("GEMINI_EMBED_BATCH_SIZE", "20"))
GEMINI_EMBED_BATCH_DELAY = float(os.getenv("GEMINI_EMBED_BATCH_DELAY", "1.5"))
GEMINI_EMBED_MAX_RETRY_WAIT = float(os.getenv("GEMINI_EMBED_MAX_RETRY_WAIT", "90"))
RAG_TOP_K = int(os.getenv("RAG_TOP_K", "8"))
RAG_MAX_CHUNKS_PER_REPO = int(os.getenv("RAG_MAX_CHUNKS_PER_REPO", "1000"))


def validate_oauth_config() -> None:
    if not all([GITHUB_CLIENT_ID, GITHUB_CLIENT_SECRET, GITHUB_REDIRECT_URI, SECRET_KEY]):
        raise RuntimeError(
            "GitHub OAuth environment variables are missing. "
            f"Check your environment file: {ENV_FILE}"
        )


def validate_gemini_config() -> str:
    if not GEMINI_API_KEY:
        raise RuntimeError(
            f"GEMINI_API_KEY is not configured. Check your environment file: {ENV_FILE}"
        )
    return GEMINI_API_KEY
