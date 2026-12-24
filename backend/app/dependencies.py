from fastapi import HTTPException, Request

from app.db import get_connection
from app.security import decrypt_token


def get_optional_session(request: Request) -> dict[str, str] | None:
    session_id = request.cookies.get("devlens_session")
    if not session_id:
        return None

    with get_connection() as connection:
        row = connection.execute(
            """
            SELECT session_id, access_token, github_login
            FROM oauth_sessions
            WHERE session_id = ?
            """,
            (session_id,),
        ).fetchone()

    if not row:
        return None

    try:
        access_token = decrypt_token(row["access_token"])
    except RuntimeError:
        return None

    return {
        "session_id": row["session_id"],
        "access_token": access_token,
        "github_login": row["github_login"],
    }


def get_authenticated_session(request: Request) -> dict[str, str]:
    session = get_optional_session(request)
    if not session:
        session_id = request.cookies.get("devlens_session")
        raise HTTPException(
            status_code=401,
            detail=(
                "Invalid or expired GitHub session."
                if session_id
                else "Please connect your GitHub account first."
            ),
        )
    return session
