import secrets

import httpx
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse

from app.config import COOKIE_SAMESITE, COOKIE_SECURE
from app.db import get_connection
from app.dependencies import get_authenticated_session
from app.security import encrypt_token
from app.services.github_oauth import (
    CLIENT_ID,
    CLIENT_SECRET,
    FRONTEND_URL,
    REDIRECT_URI,
    generate_authorization_url,
    verify_oauth_state,
)

router = APIRouter(prefix="/api/github", tags=["GitHub"])


@router.get("/login")
async def github_login(select_account: bool = True):
    authorization_url, state = generate_authorization_url(select_account=select_account)

    response = RedirectResponse(url=authorization_url, status_code=302)
    response.set_cookie(
        key="oauth_state",
        value=state,
        httponly=True,
        samesite="lax",
        secure=COOKIE_SECURE,
        max_age=600,
        path="/api/github",
    )
    return response


@router.get("/callback")
async def github_callback(
    request: Request,
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
):
    if error:
        raise HTTPException(
            status_code=400,
            detail="GitHub authorization was denied.",
        )

    if not code or not state:
        raise HTTPException(
            status_code=400,
            detail="Missing OAuth authorization code or state.",
        )

    saved_state = request.cookies.get("oauth_state")
    if not saved_state or not secrets.compare_digest(saved_state, state):
        raise HTTPException(
            status_code=400,
            detail="OAuth state mismatch.",
        )

    if not verify_oauth_state(state):
        raise HTTPException(
            status_code=400,
            detail="Invalid or expired OAuth state.",
        )

    async with httpx.AsyncClient(timeout=20.0) as client:
        token_response = await client.post(
            "https://github.com/login/oauth/access_token",
            headers={"Accept": "application/json"},
            data={
                "client_id": CLIENT_ID,
                "client_secret": CLIENT_SECRET,
                "code": code,
                "redirect_uri": REDIRECT_URI,
                "state": state,
            },
        )

        if token_response.status_code != 200:
            raise HTTPException(
                status_code=502,
                detail="Unable to exchange GitHub authorization code.",
            )

        token_data = token_response.json()
        access_token = token_data.get("access_token")
        if not access_token:
            raise HTTPException(
                status_code=400,
                detail="GitHub did not return an access token.",
            )

        user_response = await client.get(
            "https://api.github.com/user",
            headers={
                "Authorization": f"Bearer {access_token}",
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
            },
        )

        if user_response.status_code != 200:
            raise HTTPException(
                status_code=502,
                detail="Unable to retrieve GitHub account.",
            )

        github_user = user_response.json()

    github_login_name = github_user["login"]
    session_id = secrets.token_urlsafe(32)

    with get_connection() as connection:
        connection.execute(
            """
            INSERT INTO oauth_sessions (session_id, access_token, github_login)
            VALUES (?, ?, ?)
            """,
            (session_id, encrypt_token(access_token), github_login_name),
        )

    response = RedirectResponse(url=f"{FRONTEND_URL}/dashboard", status_code=303)
    response.set_cookie(
        key="devlens_session",
        value=session_id,
        httponly=True,
        secure=COOKIE_SECURE,
        samesite=COOKIE_SAMESITE,
        max_age=604800,
        path="/",
    )
    response.delete_cookie(
        key="oauth_state",
        path="/api/github",
        httponly=True,
        secure=COOKIE_SECURE,
        samesite="lax",
    )
    return response


@router.get("/session")
async def get_session_status(request: Request):
    session_id = request.cookies.get("devlens_session")
    if not session_id:
        return {"authenticated": False, "github_login": None}

    with get_connection() as connection:
        row = connection.execute(
            "SELECT github_login FROM oauth_sessions WHERE session_id = ?",
            (session_id,),
        ).fetchone()

    if not row:
        return {"authenticated": False, "github_login": None}

    return {"authenticated": True, "github_login": row["github_login"]}


@router.post("/logout")
async def logout(request: Request):
    session_id = request.cookies.get("devlens_session")
    if session_id:
        with get_connection() as connection:
            connection.execute(
                "DELETE FROM oauth_sessions WHERE session_id = ?",
                (session_id,),
            )

    json_response = JSONResponse(
        {
            "success": True,
            "message": "Signed out of DevLens AI.",
            "github_logout_url": "https://github.com/logout",
        }
    )
    json_response.delete_cookie(
        key="devlens_session",
        path="/",
        httponly=True,
        secure=COOKIE_SECURE,
        samesite=COOKIE_SAMESITE,
    )
    json_response.delete_cookie(
        key="oauth_state",
        path="/api/github",
        httponly=True,
        secure=COOKIE_SECURE,
        samesite="lax",
    )
    return json_response


@router.get("/repositories")
async def get_repositories(request: Request):
    session = get_authenticated_session(request)

    async with httpx.AsyncClient(timeout=20.0) as client:
        response = await client.get(
            "https://api.github.com/user/repos",
            params={
                "sort": "updated",
                "per_page": 100,
                "type": "owner",
            },
            headers={
                "Authorization": f"Bearer {session['access_token']}",
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
            },
        )

    if response.status_code != 200:
        raise HTTPException(
            status_code=502,
            detail="Unable to retrieve GitHub repositories.",
        )

    repositories = response.json()

    return {
        "github_login": session["github_login"],
        "count": len(repositories),
        "repositories": [
            {
                "id": repo["id"],
                "owner": repo["owner"]["login"],
                "name": repo["name"],
                "full_name": repo["full_name"],
                "description": repo["description"],
                "language": repo["language"],
                "stars": repo["stargazers_count"],
                "size_kb": repo.get("size", 0),
                "default_branch": repo.get("default_branch"),
                "url": repo["html_url"],
                "private": repo["private"],
            }
            for repo in repositories
        ],
    }
