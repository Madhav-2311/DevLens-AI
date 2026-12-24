from fastapi import APIRouter, HTTPException, Query
from starlette.concurrency import run_in_threadpool

from app.services.analysis_service import (
    analyze_change_impact,
    analyze_repository,
    generate_ai_analysis_summary,
    generate_repository_docs,
)
from app.services.gemini_service import GeminiRateLimitError

router = APIRouter(
    prefix="/api/repositories",
    tags=["Analysis"],
)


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


@router.get("/{owner}/{repo}/analysis")
async def get_repository_analysis(owner: str, repo: str):
    try:
        return await run_in_threadpool(analyze_repository, owner, repo)
    except (ValueError, FileNotFoundError, RuntimeError) as error:
        _handle_error(error)


@router.post("/{owner}/{repo}/analysis/ai-summary")
async def create_ai_analysis_summary(owner: str, repo: str):
    try:
        return await run_in_threadpool(generate_ai_analysis_summary, owner, repo)
    except (ValueError, FileNotFoundError, RuntimeError) as error:
        _handle_error(error)


@router.get("/{owner}/{repo}/analysis/impact")
async def get_change_impact(
    owner: str,
    repo: str,
    path: str = Query(..., min_length=1),
):
    try:
        return await run_in_threadpool(analyze_change_impact, owner, repo, path)
    except (ValueError, FileNotFoundError, RuntimeError) as error:
        _handle_error(error)


@router.post("/{owner}/{repo}/analysis/docs")
async def create_repository_docs(owner: str, repo: str):
    try:
        return await run_in_threadpool(generate_repository_docs, owner, repo)
    except (ValueError, FileNotFoundError, RuntimeError) as error:
        _handle_error(error)
