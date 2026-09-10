"""X (Twitter) OAuth 2.0 + API v2 posting.

Same shape as facebook_service / linkedin_service so publisher_service can treat all
four platforms alike, with two things specific to X:

  * PKCE is mandatory. The code verifier is generated when the login URL is built and
    must be sent back on the token exchange, so it rides along in the OAuth state store
    rather than being re-derived.
  * Access tokens live only ~2 hours. The offline.access scope is requested so a refresh
    token comes back, and publish_post refreshes on demand rather than making the user
    reconnect several times a day.
"""

import base64
import hashlib
import mimetypes
import os
import secrets
import requests
from urllib.parse import urlencode

from config import X_CLIENT_ID, X_CLIENT_SECRET, X_REDIRECT_URI

AUTH_URL = "https://x.com/i/oauth2/authorize"
TOKEN_URL = "https://api.x.com/2/oauth2/token"
ME_URL = "https://api.x.com/2/users/me"
TWEETS_URL = "https://api.x.com/2/tweets"
MEDIA_UPLOAD_URL = "https://api.x.com/2/media/upload"

# tweet.write posts, users.read identifies the account, media.write attaches images,
# and offline.access is what makes X return a refresh token at all.
SCOPES = ["tweet.read", "tweet.write", "users.read", "media.write", "offline.access"]

# X rejects a tweet over this; the caller trims rather than letting the API 403.
MAX_TWEET_LENGTH = 280


def is_configured():
    """True once real credentials are in .env - the Connections page uses this to
    explain why the Connect button will not work yet instead of failing at X."""
    return bool(X_CLIENT_ID and not X_CLIENT_ID.startswith("your_"))


def generate_state():
    return secrets.token_urlsafe(24)


def _b64url(raw_bytes):
    """base64url without padding, which is what the PKCE spec expects."""
    return base64.urlsafe_b64encode(raw_bytes).decode().rstrip("=")


def generate_pkce_pair():
    """Return (code_verifier, code_challenge) for the S256 PKCE method."""
    code_verifier = _b64url(secrets.token_bytes(32))
    code_challenge = _b64url(hashlib.sha256(code_verifier.encode()).digest())
    return code_verifier, code_challenge


def get_login_url(state, code_challenge):
    params = {
        "response_type": "code",
        "client_id": X_CLIENT_ID,
        "redirect_uri": X_REDIRECT_URI,
        "scope": " ".join(SCOPES),
        "state": state,
        "code_challenge": code_challenge,
        "code_challenge_method": "S256",
    }
    return AUTH_URL + "?" + urlencode(params)


def _token_request(payload):
    """POST to the token endpoint.

    A confidential app authenticates with HTTP Basic; a public app (no secret) sends
    only the client_id in the body. Which one an app is was chosen when it was created
    on the X developer portal, so this follows whether a secret is configured.
    """
    headers = {"Content-Type": "application/x-www-form-urlencoded"}

    if X_CLIENT_SECRET:
        basic = base64.b64encode(f"{X_CLIENT_ID}:{X_CLIENT_SECRET}".encode()).decode()
        headers["Authorization"] = f"Basic {basic}"
    else:
        payload = dict(payload, client_id=X_CLIENT_ID)

    response = requests.post(TOKEN_URL, data=payload, headers=headers, timeout=30)
    return response.json()


def get_access_token(code, code_verifier):
    """Exchange the callback's code for tokens. Returns X's raw JSON, which carries
    access_token, expires_in (~7200s) and refresh_token."""
    return _token_request({
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": X_REDIRECT_URI,
        "code_verifier": code_verifier,
    })


def refresh_access_token(refresh_token):
    """Trade a refresh token for a fresh access token. X rotates refresh tokens, so the
    response's new refresh_token must be saved over the old one."""
    return _token_request({
        "grant_type": "refresh_token",
        "refresh_token": refresh_token,
    })


def get_user_profile(access_token):
    """The authenticated account: id, name, username."""
    response = requests.get(
        ME_URL,
        headers={"Authorization": f"Bearer {access_token}"},
        timeout=30,
    )
    return response.json()


def _media_kind(file_path):
    """Return (mime_type, media_category) for an upload.

    The v2 upload endpoint rejects a request that doesn't name the category, and the
    category is what tells X how the file will be used - an image destined for a post
    is "tweet_image" even though it's uploaded through a general media endpoint.
    """
    mime_type = mimetypes.guess_type(file_path)[0] or "application/octet-stream"

    if mime_type == "image/gif":
        category = "tweet_gif"
    elif mime_type.startswith("video/"):
        category = "tweet_video"
    else:
        category = "tweet_image"

    return mime_type, category


def upload_media(access_token, image_path):
    """Upload an image and return its media id.

    Unlike Threads, X takes the bytes directly, so a local file works without hosting.
    """
    mime_type, media_category = _media_kind(image_path)

    with open(image_path, "rb") as image_file:
        response = requests.post(
            MEDIA_UPLOAD_URL,
            headers={"Authorization": f"Bearer {access_token}"},
            files={"media": (os.path.basename(image_path), image_file, mime_type)},
            data={"media_category": media_category, "media_type": mime_type},
            timeout=120,
        )

    if response.status_code not in (200, 201):
        raise Exception(f"X media upload failed ({response.status_code}): {response.text}")

    payload = response.json()
    # v2 returns {"data": {"id": ...}}; the older shape is a flat media_id_string.
    media_id = (payload.get("data") or {}).get("id") or payload.get("media_id_string")
    if not media_id:
        raise Exception(f"X media upload returned no media id: {payload}")
    return media_id


def publish_post(access_token, text, image_path=None):
    """Post a tweet, optionally with one image. Returns the tweet id."""
    body = {"text": text[:MAX_TWEET_LENGTH]}

    if image_path:
        body["media"] = {"media_ids": [upload_media(access_token, image_path)]}

    response = requests.post(
        TWEETS_URL,
        headers={
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json",
        },
        json=body,
        timeout=60,
    )

    if response.status_code not in (200, 201):
        try:
            payload = response.json()
            detail = payload.get("detail") or payload.get("title") or response.text
        except ValueError:
            detail = response.text
        raise Exception(f"X API error ({response.status_code}): {detail}")

    return (response.json().get("data") or {}).get("id")


def post_url_for(tweet_id, username=None):
    """Browser URL for a tweet, for the 'View post' link in the dashboard."""
    if not tweet_id:
        return "https://x.com/"
    return f"https://x.com/{username or 'i'}/status/{tweet_id}"
