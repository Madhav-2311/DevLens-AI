from fastapi import APIRouter, HTTPException, Query
from starlette.concurrency import run_in_threadpool

from app.services.indexer_service import (
    get_repository_overview,
    get_repository_tree,
    index_repository,
    read_repository_file,
    search_chunks,
    search_symbols,
)

router = APIRouter(
    prefix="/api/repositories",
    tags=["Indexing & Explorer"],
)


def _handle_errors(error: Exception) -> None:
    if isinstance(error, ValueError):
        raise HTTPException(status_code=400, detail=str(error)) from error
    if isinstance(error, FileNotFoundError):
        raise HTTPException(status_code=404, detail=str(error)) from error
    if isinstance(error, RuntimeError):
        raise HTTPException(status_code=500, detail=str(error)) from error
    raise error


@router.post("/{owner}/{repo}/index")
async def trigger_repository_index(owner: str, repo: str):
    try:
        return await run_in_threadpool(index_repository, owner, repo)
    except (ValueError, FileNotFoundError, RuntimeError) as error:
        _handle_errors(error)


@router.get("/{owner}/{repo}/overview")
async def repository_overview(owner: str, repo: str):
    try:
        return await run_in_threadpool(get_repository_overview, owner, repo)
    except (ValueError, FileNotFoundError, RuntimeError) as error:
        _handle_errors(error)


@router.get("/{owner}/{repo}/tree")
async def repository_tree(owner: str, repo: str):
    try:
        return await run_in_threadpool(get_repository_tree, owner, repo)
    except (ValueError, FileNotFoundError, RuntimeError) as error:
        _handle_errors(error)


@router.get("/{owner}/{repo}/file")
async def repository_file(
    owner: str,
    repo: str,
    path: str = Query(..., min_length=1),
):
    try:
        return await run_in_threadpool(read_repository_file, owner, repo, path)
    except (ValueError, FileNotFoundError, RuntimeError) as error:
        _handle_errors(error)


@router.get("/{owner}/{repo}/symbols")
async def repository_symbols(
    owner: str,
    repo: str,
    q: str = Query(default=""),
    kind: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
):
    try:
        return await run_in_threadpool(search_symbols, owner, repo, q, kind, limit)
    except (ValueError, FileNotFoundError, RuntimeError) as error:
        _handle_errors(error)


@router.get("/{owner}/{repo}/search")
async def repository_search(
    owner: str,
    repo: str,
    q: str = Query(..., min_length=1),
    limit: int = Query(default=20, ge=1, le=100),
):
    try:
        return await run_in_threadpool(search_chunks, owner, repo, q, limit)
    except (ValueError, FileNotFoundError, RuntimeError) as error:
        _handle_errors(error)
