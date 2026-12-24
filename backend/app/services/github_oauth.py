from urllib.parse import urlencode

from itsdangerous import URLSafeTimedSerializer

from app.config import (
    FRONTEND_URL,
    GITHUB_CLIENT_ID as CLIENT_ID,
    GITHUB_CLIENT_SECRET as CLIENT_SECRET,
    GITHUB_REDIRECT_URI as REDIRECT_URI,
    SECRET_KEY,
    validate_oauth_config,
)

# Validate required OAuth environment variables.
validate_oauth_config()
assert SECRET_KEY is not None

# Create serializer for OAuth state validation.
state_serializer = URLSafeTimedSerializer(
    SECRET_KEY,
    salt="github-oauth-state",
)


def generate_authorization_url(*, select_account: bool = True) -> tuple[str, str]:
    state = state_serializer.dumps({"provider": "github"})
    query: dict[str, str] = {
        "client_id": CLIENT_ID or "",
        "redirect_uri": REDIRECT_URI or "",
        "scope": "read:user public_repo",
        "state": state,
    }
    if select_account:
        # Ask GitHub to display the account chooser instead of silently reusing
        # the currently signed-in browser session after logout.
        query["prompt"] = "select_account"
    url = f"https://github.com/login/oauth/authorize?{urlencode(query)}"
    return url, state


def verify_oauth_state(state: str) -> bool:
    try:
        data = state_serializer.loads(state, max_age=600)
        return isinstance(data, dict) and data.get("provider") == "github"
    except Exception:
        return False


__all__ = [
    "CLIENT_ID",
    "CLIENT_SECRET",
    "REDIRECT_URI",
    "FRONTEND_URL",
    "generate_authorization_url",
    "verify_oauth_state",
]
