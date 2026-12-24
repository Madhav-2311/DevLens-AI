import httpx
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool

from app.config import CLONE_MAX_SIZE_MB
from app.dependencies import get_optional_session
from app.services.repository_service import (
    clone_repository,
    delete_cloned_repository,
    get_cloned_repository,
    list_cloned_repositories,
    validate_repository_name,
)

router = APIRouter(
    prefix="/api/repositories",
    tags=["Repositories"],
)


class CloneRequest(BaseModel):
    owner: str
    repo: str
    reclone: bool = False


@router.get("")
async def get_cloned_repositories():
    repositories = await run_in_threadpool(list_cloned_repositories)
    return {"count": len(repositories), "repositories": repositories}


@router.post("/clone")
async def clone_github_repository(
    data: CloneRequest,
    request: Request,
):
    if not validate_repository_name(data.owner):
        raise HTTPException(status_code=400, detail="Invalid GitHub username.")

    if not validate_repository_name(data.repo):
        raise HTTPException(status_code=400, detail="Invalid repository name.")

    session = get_optional_session(request)
    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if session:
        headers["Authorization"] = f"Bearer {session['access_token']}"

    async with httpx.AsyncClient(timeout=20.0, follow_redirects=True) as client:
        response = await client.get(
            f"https://api.github.com/repos/{data.owner}/{data.repo}",
            headers=headers,
        )

    is_rate_limited = (
        response.status_code == 403
        and not session
        and response.headers.get("x-ratelimit-remaining") == "0"
    )

    if response.status_code == 404:
        raise HTTPException(
            status_code=404,
            detail=f"GitHub repository '{data.owner}/{data.repo}' was not found or is not accessible.",
        )

    if response.status_code in (401, 403) and not is_rate_limited:
        raise HTTPException(
            status_code=response.status_code,
            detail="GitHub denied access to this repository. Check your OAuth session or permissions.",
        )

    if response.status_code != 200 and not is_rate_limited:
        raise HTTPException(
            status_code=502,
            detail={
                "message": "Unable to verify GitHub repository.",
                "github_status": response.status_code,
            },
        )

    if is_rate_limited:
        owner_login = data.owner
        repo_name = data.repo
        repo_url = f"https://github.com/{data.owner}/{data.repo}"
        is_private = False
        default_branch = None
    else:
        github_repo = response.json()

        if github_repo.get("private"):
            raise HTTPException(
                status_code=403,
                detail=(
                    "Private repository cloning is not yet supported with the current "
                    "OAuth scope (read:user public_repo). Enable the 'repo' scope and "
                    "authenticated Git transport to clone private repositories."
                ),
            )

        size_kb = int(github_repo.get("size") or 0)
        if CLONE_MAX_SIZE_MB > 0 and size_kb > CLONE_MAX_SIZE_MB * 1024:
            raise HTTPException(
                status_code=413,
                detail=(
                    f"Repository size ({size_kb / 1024:.1f} MB) exceeds the configured "
                    f"limit of {CLONE_MAX_SIZE_MB} MB."
                ),
            )

        owner_login = github_repo["owner"]["login"]
        repo_name = github_repo["name"]
        repo_url = github_repo.get("html_url")
        is_private = bool(github_repo.get("private"))
        default_branch = github_repo.get("default_branch")

    try:
        return await run_in_threadpool(
            clone_repository,
            owner_login,
            repo_name,
            reclone=data.reclone,
            repo_url=repo_url,
            is_private=is_private,
            default_branch=default_branch,
        )
    except FileExistsError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    except RuntimeError as error:
        raise HTTPException(status_code=502, detail=str(error)) from error


@router.get("/{owner}/{repo}")
async def get_repository_status(owner: str, repo: str):
    try:
        record = await run_in_threadpool(get_cloned_repository, owner, repo)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error

    if record is None:
        raise HTTPException(
            status_code=404,
            detail=f"Repository '{owner}/{repo}' has not been cloned yet.",
        )

    return record


@router.delete("/{owner}/{repo}")
async def remove_cloned_repository(owner: str, repo: str):
    try:
        return await run_in_threadpool(delete_cloned_repository, owner, repo)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    except FileNotFoundError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except RuntimeError as error:
        raise HTTPException(status_code=500, detail=str(error)) from error
