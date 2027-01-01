import sys
import os

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fastapi import APIRouter
from fastapi.responses import HTMLResponse

from db import save_connection, log_event
from routers._callback_page import success_page, error_page
from services import youtube_service
from services.oauth_state import consume_state

router = APIRouter()


@router.get("/youtube/callback", response_class=HTMLResponse)
def youtube_callback(code: str = None, state: str = None, error: str = None):
    """Google redirects here after the user approves (or declines) access."""
    if not consume_state("youtube", state):
        return error_page(
            "YouTube", "This login link is no longer valid.",
            "The state token was missing, already used, or older than 10 minutes. "
            "Go back to the Connections page and click Connect YouTube again.",
        )
    if error or not code:
        return error_page("YouTube", "Google did not grant access.", error)

    try:
        tokens = youtube_service.exchange_code(code)
        access_token = tokens.get("access_token")
        if not access_token:
            return error_page("YouTube", "Could not exchange the login code for a token.",
                              tokens.get("error_description") or tokens.get("error"))
        if not tokens.get("refresh_token"):
            return error_page("YouTube", "Google did not return a long-lived login. "
                                         "Try connecting again.")
        channel = youtube_service.get_channel(access_token)
    except youtube_service.YouTubeError as e:
        return error_page("YouTube", "Signed in, but could not read the channel.", e)

    if not channel:
        return error_page("YouTube", "This Google account has no YouTube channel. "
                                     "Create one on YouTube, then connect again.")

    channel_id, title = channel
    save_connection("youtube", channel_id, access_token,
                    refresh_token=tokens["refresh_token"],
                    expires_in=tokens.get("expires_in"), account_name=title)
    log_event(None, "youtube_connect", "success", f"Connected as {title} ({channel_id})")
    return success_page("YouTube", title, accent="#FF0000")
