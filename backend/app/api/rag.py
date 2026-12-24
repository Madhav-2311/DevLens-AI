from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from app.config import RAG_TOP_K
from app.services.gemini_service import GeminiRateLimitError
from app.services.rag_service import (
    ask_repository,
    get_embeddings_status,
    index_repository_embeddings,
    semantic_search,
)

router = APIRouter(
    prefix="/api/repositories",
    tags=["AI & Semantic Search"],
)


class ChatMessage(BaseModel):
    role: str
    content: str


class ChatRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=2000)
    top_k: int = Field(default=RAG_TOP_K, ge=1, le=20)
    history: list[ChatMessage] = Field(default_factory=list)


def _handle_error(error: Exception) -> None:
    if isinstance(error, GeminiRateLimitError):
        raise HTTPException(status_code=429, detail=str(error)) from error
    if isinstance(error, ValueError):
        raise HTTPException(status_code=400, detail=str(error)) from error
    if isinstance(error, FileNotFoundError):
        raise HTTPException(status_code=404, detail=str(error)) from error
    if isinstance(error, RuntimeError):
        raise HTTPException(status_code=502, detail=str(error)) from error
    raise error


@router.get("/{owner}/{repo}/embeddings/status")
async def embeddings_status(owner: str, repo: str):
    try:
        return await run_in_threadpool(get_embeddings_status, owner, repo)
    except (ValueError, FileNotFoundError, RuntimeError) as error:
        _handle_error(error)


@router.post("/{owner}/{repo}/embeddings")
async def build_embeddings(owner: str, repo: str):
    try:
        return await run_in_threadpool(index_repository_embeddings, owner, repo)
    except (ValueError, FileNotFoundError, RuntimeError) as error:
        _handle_error(error)


@router.get("/{owner}/{repo}/semantic-search")
async def repository_semantic_search(
    owner: str,
    repo: str,
    q: str = Query(..., min_length=1),
    top_k: int = Query(default=RAG_TOP_K, ge=1, le=25),
):
    try:
        return await run_in_threadpool(semantic_search, owner, repo, q, top_k)
    except (ValueError, FileNotFoundError, RuntimeError) as error:
        _handle_error(error)


@router.post("/{owner}/{repo}/chat")
async def chat_with_repository(
    owner: str,
    repo: str,
    body: ChatRequest,
):
    try:
        return await run_in_threadpool(
            ask_repository,
            owner,
            repo,
            body.question,
            top_k=body.top_k,
            history=[m.model_dump() for m in body.history],
        )
    except (ValueError, FileNotFoundError, RuntimeError) as error:
        _handle_error(error)
