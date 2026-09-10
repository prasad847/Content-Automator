"""Threads (Meta) OAuth + publishing.

Same shape as the other platform services, with two things specific to Threads:

  * Publishing is two calls, not one: a media container is created first, then published
    by its creation id. A single POST does nothing on its own.
  * Images cannot be uploaded. The API takes `image_url` and fetches it, so the file has
    to already be reachable on the public internet. PUBLIC_MEDIA_BASE_URL in .env is what
    turns a local generated image into such a URL; without it, posts go out text-only.

Tokens from the code exchange last about an hour, so the callback immediately trades up
for a long-lived (~60 day) one, which can then be refreshed in place.
"""

import os
import secrets
import requests
from urllib.parse import urlencode

from config import (
    THREADS_APP_ID,
    THREADS_APP_SECRET,
    THREADS_REDIRECT_URI,
    PUBLIC_MEDIA_BASE_URL,
)

AUTH_URL = "https://threads.net/oauth/authorize"
TOKEN_URL = "https://graph.threads.net/oauth/access_token"
LONG_LIVED_URL = "https://graph.threads.net/access_token"
REFRESH_URL = "https://graph.threads.net/refresh_access_token"
GRAPH_BASE = "https://graph.threads.net/v1.0"

# threads_basic identifies the account; threads_content_publish is what allows posting.
SCOPES = ["threads_basic", "threads_content_publish"]

MAX_POST_LENGTH = 500


def is_configured():
    """True once real credentials are in .env - the Connections page uses this to
    explain why the Connect button will not work yet instead of failing at Threads."""
    return bool(
        THREADS_APP_ID
        and THREADS_APP_SECRET
        and not THREADS_APP_ID.startswith("your_")
    )


def generate_state():
    return secrets.token_urlsafe(24)


def get_login_url(state):
    params = {
        "client_id": THREADS_APP_ID,
        "redirect_uri": THREADS_REDIRECT_URI,
        "scope": ",".join(SCOPES),
        "response_type": "code",
        "state": state,
    }
    return AUTH_URL + "?" + urlencode(params)


def get_access_token(code):
    """Exchange the callback's code for a short-lived token. Returns Threads' raw JSON,
    carrying access_token and user_id."""
    response = requests.post(
        TOKEN_URL,
        data={
            "client_id": THREADS_APP_ID,
            "client_secret": THREADS_APP_SECRET,
            "grant_type": "authorization_code",
            "redirect_uri": THREADS_REDIRECT_URI,
            "code": code,
        },
        timeout=30,
    )
    return response.json()


def exchange_for_long_lived_token(short_lived_token):
    """Trade the ~1 hour token from the code exchange for a ~60 day one.

    Worth doing immediately at connect time: without it the connection stops working
    within the hour, in the same way Facebook Page tokens did before their exchange.
    """
    response = requests.get(
        LONG_LIVED_URL,
        params={
            "grant_type": "th_exchange_token",
            "client_secret": THREADS_APP_SECRET,
            "access_token": short_lived_token,
        },
        timeout=30,
    )
    return response.json()


def refresh_access_token(access_token):
    """Extend an unexpired long-lived token by another ~60 days. Threads refreshes the
    access token itself rather than issuing a separate refresh token."""
    response = requests.get(
        REFRESH_URL,
        params={"grant_type": "th_refresh_token", "access_token": access_token},
        timeout=30,
    )
    return response.json()


def get_user_profile(access_token):
    """The authenticated account: id, username."""
    response = requests.get(
        f"{GRAPH_BASE}/me",
        params={"fields": "id,username", "access_token": access_token},
        timeout=30,
    )
    return response.json()


def public_image_url(image_path):
    """Turn a local generated image into a public URL, or None if none is possible.

    Threads fetches the image itself, so a path on this machine is useless to it. Only
    files under the generated images folder can be mapped, and only when
    PUBLIC_MEDIA_BASE_URL says where that folder is served from.
    """
    if not image_path or not PUBLIC_MEDIA_BASE_URL:
        return None
    return f"{PUBLIC_MEDIA_BASE_URL}/{os.path.basename(image_path)}"


def _create_container(access_token, user_id, text, image_url=None):
    params = {
        "media_type": "IMAGE" if image_url else "TEXT",
        "text": text[:MAX_POST_LENGTH],
        "access_token": access_token,
    }
    if image_url:
        params["image_url"] = image_url

    response = requests.post(f"{GRAPH_BASE}/{user_id}/threads", data=params, timeout=60)
    payload = response.json()

    if "id" not in payload:
        raise Exception(f"Threads could not create the post container: {payload}")
    return payload["id"]


def _publish_container(access_token, user_id, creation_id):
    response = requests.post(
        f"{GRAPH_BASE}/{user_id}/threads_publish",
        data={"creation_id": creation_id, "access_token": access_token},
        timeout=60,
    )
    payload = response.json()

    if "id" not in payload:
        raise Exception(f"Threads could not publish the post: {payload}")
    return payload["id"]


def publish_post(access_token, user_id, text, image_path=None):
    """Create then publish a Threads post. Returns the published post id.

    An image is only attached when it can be exposed publicly; otherwise the post still
    goes out as text rather than failing, since the caption is the substance of it.
    """
    image_url = public_image_url(image_path)
    creation_id = _create_container(access_token, user_id, text, image_url)
    return _publish_container(access_token, user_id, creation_id)


def post_url_for(post_id, username=None):
    """Browser URL for a post, for the 'View post' link in the dashboard."""
    if not post_id:
        return "https://www.threads.net/"
    if username:
        return f"https://www.threads.net/@{username}/post/{post_id}"
    return f"https://www.threads.net/t/{post_id}"
