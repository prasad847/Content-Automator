import sys
import os

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fastapi import APIRouter, FastAPI
from fastapi.responses import HTMLResponse

from db import save_connection, log_event
from routers._callback_page import success_page, error_page
from services.oauth_state import consume_state
from services.x_service import get_access_token, get_user_profile

router = APIRouter()


@router.get("/x/callback", response_class=HTMLResponse)
def x_callback(code: str = None, state: str = None,
               error: str = None, error_description: str = None):
    """X redirects here after the user approves the OAuth dialog."""
    if error:
        return error_page("X", "X returned an error.", error_description or error)

    if not code:
        return error_page("X", "X did not send an authorization code.")

    # The stored entry carries the PKCE code verifier generated when the login URL was
    # built. Without it the token exchange cannot complete, so an unknown state is fatal
    # here rather than merely a CSRF signal.
    entry = consume_state("x", state)
    if not entry:
        return error_page(
            "X",
            "This login link is no longer valid.",
            "The state token was missing, already used, or older than 10 minutes. "
            "Go back to the Connections page and click Connect X again.",
        )

    code_verifier = (entry.get("extra") or {}).get("code_verifier")
    if not code_verifier:
        return error_page("X", "The PKCE verifier for this login was lost. Try connecting again.")

    token_response = get_access_token(code, code_verifier)
    access_token = token_response.get("access_token")
    if not access_token:
        return error_page("X", "Could not exchange the login code for a token.", token_response)

    profile = get_user_profile(access_token)
    user = profile.get("data") or {}
    user_id = user.get("id")
    if not user_id:
        return error_page("X", "Signed in, but could not read the account.", profile)

    username = user.get("username") or user_id
    save_connection(
        "x",
        user_id,
        access_token,
        refresh_token=token_response.get("refresh_token"),
        expires_in=token_response.get("expires_in"),
        account_name=f"@{username}",
    )
    log_event(None, "x_connect", "success", f"Connected as @{username} ({user_id})")

    return success_page("X", f"@{username}", accent="#111111")


# Kept so `uvicorn routers.x:app` still works standalone; routers/oauth_server.py is the
# entry point that serves this alongside the other callbacks.
app = FastAPI()
app.include_router(router)
