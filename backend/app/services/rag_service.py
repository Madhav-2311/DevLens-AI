import time
import threading
from datetime import datetime, timezone

import chromadb

from app.config import (
    CHROMA_PERSIST_DIR,
    GEMINI_EMBED_BATCH_DELAY,
    GEMINI_EMBED_BATCH_SIZE,
    GEMINI_EMBEDDING_MODEL,
    RAG_MAX_CHUNKS_PER_REPO,
    RAG_TOP_K,
)
from app.db import get_connection
from app.services.gemini_service import (
    GeminiRateLimitError,
    embed_batch,
    embed_query,
    generate_grounded_answer,
)
from app.services.repository_service import resolve_repository_path

_client_lock = threading.Lock()
_chroma_client = None


def _get_chroma_client():
    global _chroma_client
    with _client_lock:
        if _chroma_client is None:
            CHROMA_PERSIST_DIR.mkdir(parents=True, exist_ok=True)
            _chroma_client = chromadb.PersistentClient(path=str(CHROMA_PERSIST_DIR))
        return _chroma_client


def _collection_name(repository_id: int) -> str:
    return f"devlens_repo_{repository_id}"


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


def _format_chunk_for_embedding(row) -> str:
    header_parts = [
        f"File: {row['rel_path']}",
        f"Language: {row['language']}",
        f"Lines: {row['line_start']}-{row['line_end']}",
    ]
    if row["symbol_name"]:
        header_parts.append(f"Symbol: {row['symbol_kind'] or 'symbol'} {row['symbol_name']}")
    return "\n".join(header_parts) + "\n\n" + row["content"]


def delete_repository_embeddings(repository_id: int) -> None:
    try:
        client = _get_chroma_client()
        client.delete_collection(_collection_name(repository_id))
    except Exception:
        # Collection may not exist yet; safe to ignore during delete/reclone cleanup.
        pass


def get_embeddings_status(owner: str, repo: str) -> dict:
    record = _get_repo_record(owner, repo)
    return {
        "repository": record["full_name"],
        "ready": bool(record["embeddings_indexed_at"]) and (record["embeddings_count"] or 0) > 0,
        "embeddings_indexed_at": record["embeddings_indexed_at"],
        "embeddings_count": record["embeddings_count"] or 0,
        "embeddings_model": record["embeddings_model"],
        "indexed_chunk_count": record["indexed_chunk_count"] or 0,
        "vector_store": "chroma",
    }


def index_repository_embeddings(owner: str, repo: str) -> dict:
    record = _get_repo_record(owner, repo)
    repository_id = record["id"]

    with get_connection() as connection:
        rows = connection.execute(
            """
            SELECT id, rel_path, language, symbol_name, symbol_kind,
                   line_start, line_end, content
            FROM indexed_chunks
            WHERE repository_id = ?
            ORDER BY rel_path ASC, line_start ASC
            LIMIT ?
            """,
            (repository_id, RAG_MAX_CHUNKS_PER_REPO),
        ).fetchall()

    if not rows:
        raise ValueError(
            f"Repository '{record['full_name']}' has no indexed code chunks yet. "
            "Run indexing first."
        )

    client = _get_chroma_client()
    name = _collection_name(repository_id)
    target_ids = [f"chunk_{row['id']}" for row in rows]
    target_id_set = set(target_ids)

    # Reuse existing collection when model matches so interrupted runs resume cleanly.
    can_resume = record["embeddings_model"] in (None, GEMINI_EMBEDDING_MODEL)
    existing_ids: set[str] = set()
    if can_resume:
        try:
            collection = client.get_collection(name)
            stored = collection.get(include=[])
            stored_ids = stored.get("ids", [])
            stale_ids = [cid for cid in stored_ids if cid not in target_id_set]
            if stale_ids:
                collection.delete(ids=stale_ids)
            existing_ids = {cid for cid in stored_ids if cid in target_id_set}
        except Exception:
            collection = client.create_collection(
                name=name,
                metadata={"hnsw:space": "cosine", "repository": record["full_name"]},
            )
    else:
        try:
            client.delete_collection(name)
        except Exception:
            pass
        collection = client.create_collection(
            name=name,
            metadata={"hnsw:space": "cosine", "repository": record["full_name"]},
        )

    pending_rows = [row for row in rows if f"chunk_{row['id']}" not in existing_ids]
    batch_size = max(1, min(GEMINI_EMBED_BATCH_SIZE, 100))
    saved_count = len(existing_ids)

    for start in range(0, len(pending_rows), batch_size):
        if start > 0 and GEMINI_EMBED_BATCH_DELAY > 0:
            time.sleep(GEMINI_EMBED_BATCH_DELAY)

        batch_rows = pending_rows[start : start + batch_size]
        batch_docs = [_format_chunk_for_embedding(row) for row in batch_rows]
        try:
            batch_vectors = embed_batch(
                batch_docs,
                task_type="RETRIEVAL_DOCUMENT",
                model=GEMINI_EMBEDDING_MODEL,
            )
        except GeminiRateLimitError as error:
            with get_connection() as connection:
                connection.execute(
                    """
                    UPDATE cloned_repositories
                    SET embeddings_count = ?,
                        embeddings_model = ?
                    WHERE id = ?
                    """,
                    (saved_count, GEMINI_EMBEDDING_MODEL, repository_id),
                )
            raise GeminiRateLimitError(
                f"{error} Progress saved: {saved_count}/{len(rows)} chunks embedded in Chroma. "
                "Wait ~1 minute and click Build Embeddings to resume."
            ) from error

        collection.upsert(
            ids=[f"chunk_{row['id']}" for row in batch_rows],
            embeddings=batch_vectors,
            documents=[row["content"] for row in batch_rows],
            metadatas=[
                {
                    "rel_path": row["rel_path"],
                    "language": row["language"],
                    "symbol_name": row["symbol_name"] or "",
                    "symbol_kind": row["symbol_kind"] or "",
                    "line_start": int(row["line_start"]),
                    "line_end": int(row["line_end"]),
                }
                for row in batch_rows
            ],
        )
        saved_count += len(batch_rows)

        # Persist incremental progress so interrupted runs never lose completed batches.
        with get_connection() as connection:
            connection.execute(
                """
                UPDATE cloned_repositories
                SET embeddings_count = ?,
                    embeddings_model = ?
                WHERE id = ?
                """,
                (saved_count, GEMINI_EMBEDDING_MODEL, repository_id),
            )

    embedded_at = datetime.now(timezone.utc).isoformat()
    with get_connection() as connection:
        connection.execute(
            """
            UPDATE cloned_repositories
            SET embeddings_indexed_at = ?,
                embeddings_count = ?,
                embeddings_model = ?
            WHERE id = ?
            """,
            (embedded_at, saved_count, GEMINI_EMBEDDING_MODEL, repository_id),
        )

    return {
        "success": True,
        "repository": record["full_name"],
        "vector_store": "chroma",
        "embeddings_model": GEMINI_EMBEDDING_MODEL,
        "embeddings_count": saved_count,
        "newly_embedded": len(pending_rows),
        "embeddings_indexed_at": embedded_at,
        "truncated": len(rows) < (record["indexed_chunk_count"] or 0),
    }


def semantic_search(
    owner: str,
    repo: str,
    query: str,
    top_k: int = RAG_TOP_K,
) -> dict:
    record = _get_repo_record(owner, repo)
    cleaned_query = query.strip()
    if not cleaned_query:
        return {
            "repository": record["full_name"],
            "mode": "semantic",
            "query": "",
            "count": 0,
            "results": [],
        }

    if not record["embeddings_indexed_at"] or not (record["embeddings_count"] or 0):
        raise ValueError(
            f"Embeddings have not been built for '{record['full_name']}' yet. "
            "Build embeddings first to use semantic search."
        )

    clamped_k = max(1, min(top_k, 25))
    query_vector = embed_query(cleaned_query, model=record["embeddings_model"] or GEMINI_EMBEDDING_MODEL)

    client = _get_chroma_client()
    try:
        collection = client.get_collection(_collection_name(record["id"]))
    except Exception as error:
        raise ValueError(
            f"Vector collection missing for '{record['full_name']}'. Please rebuild embeddings."
        ) from error

    available = collection.count()
    if available == 0:
        return {
            "repository": record["full_name"],
            "mode": "semantic",
            "query": cleaned_query,
            "count": 0,
            "results": [],
        }

    result = collection.query(
        query_embeddings=[query_vector],
        n_results=min(clamped_k, available),
        include=["documents", "metadatas", "distances"],
    )

    docs = result.get("documents", [[]])[0]
    metas = result.get("metadatas", [[]])[0]
    distances = result.get("distances", [[]])[0]

    items: list[dict] = []
    for doc, meta, distance in zip(docs, metas, distances):
        score = round(max(0.0, 1.0 - float(distance)), 4)
        items.append(
            {
                "rel_path": meta.get("rel_path", ""),
                "language": meta.get("language", "Text"),
                "symbol_name": meta.get("symbol_name") or None,
                "symbol_kind": meta.get("symbol_kind") or None,
                "line_start": int(meta.get("line_start", 1)),
                "line_end": int(meta.get("line_end", 1)),
                "score": score,
                "content": doc,
                "char_count": len(doc),
            }
        )

    return {
        "repository": record["full_name"],
        "mode": "semantic",
        "query": cleaned_query,
        "count": len(items),
        "results": items,
    }


def ask_repository(
    owner: str,
    repo: str,
    question: str,
    *,
    top_k: int = RAG_TOP_K,
    history: list[dict] | None = None,
) -> dict:
    cleaned_question = question.strip()
    if not cleaned_question:
        raise ValueError("Question cannot be empty.")

    retrieval = semantic_search(owner, repo, cleaned_question, top_k=top_k)
    contexts = retrieval["results"]

    llm_result = generate_grounded_answer(
        repo_name=retrieval["repository"],
        question=cleaned_question,
        contexts=contexts,
        history=history,
    )

    sources = [
        {
            "rel_path": ctx["rel_path"],
            "language": ctx["language"],
            "symbol_name": ctx["symbol_name"],
            "symbol_kind": ctx["symbol_kind"],
            "line_start": ctx["line_start"],
            "line_end": ctx["line_end"],
            "score": ctx["score"],
            "snippet": ctx["content"][:320],
        }
        for ctx in contexts
    ]

    return {
        "repository": retrieval["repository"],
        "question": cleaned_question,
        "answer": llm_result["answer"],
        "model": llm_result["model"],
        "sources": sources,
        "usage": llm_result["usage"],
    }
