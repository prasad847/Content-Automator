import sys
import os

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fastapi import APIRouter, FastAPI
from fastapi.responses import HTMLResponse

from db import save_connection, log_event
from routers._callback_page import success_page, error_page
from services.facebook_service import (
    get_access_token,
    exchange_for_long_lived_token,
    get_pages,
)

router = APIRouter()


@router.get("/facebook/callback", response_class=HTMLResponse)
def facebook_callback(code: str = None, error: str = None, error_description: str = None):
    """Facebook redirects here after the user approves the OAuth dialog."""
    if error:
        return error_page("Facebook", "Facebook returned an error.", error_description or error)

    if not code:
        return error_page("Facebook", "Facebook did not send an authorization code.")

    token_response = get_access_token(code)
    short_lived_token = token_response.get("access_token")
    if not short_lived_token:
        return error_page("Facebook", "Could not exchange the login code for a token.", token_response)

    # The code-exchange token lasts about an hour, and Page tokens inherit that
    # lifetime. Exchanging it first is what makes the saved Page token durable.
    long_lived_response = exchange_for_long_lived_token(short_lived_token)
    user_access_token = long_lived_response.get("access_token", short_lived_token)

    pages_response = get_pages(user_access_token)
    pages = pages_response.get("data", [])
    if not pages:
        return error_page(
            "Facebook",
            "No Facebook Pages found - this account doesn't manage any Pages.",
            pages_response.get("error"),
        )

    page = pages[0]
    save_connection(
        "facebook",
        page["id"],
        page["access_token"],
        account_name=page.get("name"),
    )
    log_event(None, "facebook_connect", "success", f"Connected Page: {page.get('name')} ({page['id']})")

    return success_page("Facebook", page.get("name") or page["id"], accent="#1877F2")


# Kept so `uvicorn routers.facebook:app` still works; routers/oauth_server.py is the
# entry point that serves this alongside the LinkedIn callback on one port.
app = FastAPI()
app.include_router(router)
