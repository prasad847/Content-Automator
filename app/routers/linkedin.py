import sys
import os

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fastapi import APIRouter, FastAPI
from fastapi.responses import HTMLResponse

from db import save_connection, log_event
from routers._callback_page import success_page, error_page
from services.oauth_state import consume_state
from services.linkedin_service import (
    get_access_token,
    get_author_urn,
    get_user_profile,
)
from config import LINKEDIN_AUTHOR_MODE

router = APIRouter()


@router.get("/linkedin/callback", response_class=HTMLResponse)
def linkedin_callback(code: str = None, state: str = None,
                      error: str = None, error_description: str = None):
    """LinkedIn redirects here after the user approves the OAuth dialog."""
    if error:
        return error_page("LinkedIn", "LinkedIn returned an error.", error_description or error)

    if not code:
        return error_page("LinkedIn", "LinkedIn did not send an authorization code.")

    # The state was minted when the Connect button built its URL. Rejecting an unknown
    # one stops a forged callback from attaching someone else's account.
    if not consume_state("linkedin", state):
        return error_page(
            "LinkedIn",
            "This login link is no longer valid.",
            "The state token was missing, already used, or older than 10 minutes. "
            "Go back to the Connections page and click Connect LinkedIn again.",
        )

    token_response = get_access_token(code)
    access_token = token_response.get("access_token")
    if not access_token:
        return error_page("LinkedIn", "Could not exchange the login code for a token.", token_response)

    try:
        author_urn = get_author_urn(access_token)
    except Exception as e:
        return error_page("LinkedIn", "Signed in, but could not resolve the posting account.", str(e))

    profile = get_user_profile(access_token)
    display_name = profile.get("name") or author_urn
    if LINKEDIN_AUTHOR_MODE == "organization":
        display_name = f"{display_name} (posting as Company Page)"

    save_connection(
        "linkedin",
        author_urn,
        access_token,
        refresh_token=token_response.get("refresh_token"),
        expires_in=token_response.get("expires_in"),
        account_name=display_name,
    )
    log_event(None, "linkedin_connect", "success", f"Connected as {display_name} ({author_urn})")

    return success_page("LinkedIn", display_name, accent="#0A66C2")


# Kept so `uvicorn routers.linkedin:app` still works standalone; routers/oauth_server.py
# is the entry point that serves this alongside the Facebook callback on one port.
app = FastAPI()
app.include_router(router)
