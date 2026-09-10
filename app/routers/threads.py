import sys
import os

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fastapi import APIRouter, FastAPI
from fastapi.responses import HTMLResponse

from db import save_connection, log_event
from routers._callback_page import success_page, error_page
from services.oauth_state import consume_state
from services.threads_service import (
    get_access_token,
    exchange_for_long_lived_token,
    get_user_profile,
)

router = APIRouter()


@router.get("/threads/callback", response_class=HTMLResponse)
def threads_callback(code: str = None, state: str = None,
                     error: str = None, error_description: str = None):
    """Threads redirects here after the user approves the OAuth dialog."""
    if error:
        return error_page("Threads", "Threads returned an error.", error_description or error)

    if not code:
        return error_page("Threads", "Threads did not send an authorization code.")

    if not consume_state("threads", state):
        return error_page(
            "Threads",
            "This login link is no longer valid.",
            "The state token was missing, already used, or older than 10 minutes. "
            "Go back to the Connections page and click Connect Threads again.",
        )

    # Threads appends #_ to the redirect for some flows; the code is everything before it.
    code = code.split("#")[0]

    token_response = get_access_token(code)
    short_lived_token = token_response.get("access_token")
    if not short_lived_token:
        return error_page("Threads", "Could not exchange the login code for a token.", token_response)

    # That token lasts about an hour, so trade it for the 60-day one straight away.
    long_lived = exchange_for_long_lived_token(short_lived_token)
    access_token = long_lived.get("access_token", short_lived_token)
    expires_in = long_lived.get("expires_in")

    profile = get_user_profile(access_token)
    user_id = profile.get("id") or token_response.get("user_id")
    if not user_id:
        return error_page("Threads", "Signed in, but could not read the account.", profile)

    username = profile.get("username") or str(user_id)
    save_connection(
        "threads",
        str(user_id),
        access_token,
        expires_in=expires_in,
        account_name=f"@{username}",
    )
    log_event(None, "threads_connect", "success", f"Connected as @{username} ({user_id})")

    return success_page("Threads", f"@{username}", accent="#000000")


# Kept so `uvicorn routers.threads:app` still works standalone; routers/oauth_server.py
# is the entry point that serves this alongside the other callbacks.
app = FastAPI()
app.include_router(router)
