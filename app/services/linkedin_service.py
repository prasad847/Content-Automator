"""LinkedIn OAuth 2.0 + Posts API.

Mirrors facebook_service.py in shape (get_login_url / get_access_token / publish_post)
so publisher_service can treat the two platforms the same way.

Two things differ from Facebook and drive most of the code below:
  * LinkedIn's REST endpoints are date-versioned - every /rest/* call must carry a
    LinkedIn-Version header or it is rejected.
  * Images are not multipart-uploaded with the post. They are registered first, the
    bytes are PUT to a returned URL, and the resulting image URN is referenced by the
    post. See upload_image().
"""

import os
import secrets
import requests
from urllib.parse import urlencode

from config import (
    LINKEDIN_CLIENT_ID,
    LINKEDIN_CLIENT_SECRET,
    LINKEDIN_REDIRECT_URI,
    LINKEDIN_API_VERSION,
    LINKEDIN_AUTHOR_MODE,
    LINKEDIN_ORGANIZATION_ID,
)

AUTH_URL = "https://www.linkedin.com/oauth/v2/authorization"
TOKEN_URL = "https://www.linkedin.com/oauth/v2/accessToken"
USERINFO_URL = "https://api.linkedin.com/v2/userinfo"
REST_BASE = "https://api.linkedin.com/rest"

# openid/profile identify the user; w_member_social is what actually allows posting.
# Posting as a Company Page instead needs w_organization_social, which is only granted
# through the Community Management API product.
MEMBER_SCOPES = ["openid", "profile", "w_member_social"]
ORGANIZATION_SCOPES = ["openid", "profile", "w_member_social", "w_organization_social"]


def _scopes():
    return ORGANIZATION_SCOPES if LINKEDIN_AUTHOR_MODE == "organization" else MEMBER_SCOPES


def _rest_headers(access_token, extra=None):
    headers = {
        "Authorization": f"Bearer {access_token}",
        "LinkedIn-Version": LINKEDIN_API_VERSION,
        "X-Restli-Protocol-Version": "2.0.0",
    }
    if extra:
        headers.update(extra)
    return headers


def _check_version_error(payload):
    """Turn LinkedIn's version rejection into an instruction rather than a raw code.

    LinkedIn retires API versions on a rolling ~12-month window, so a value that worked
    for months starts failing every call at once. That looks alarming but is a one-line
    config fix, and this is the only place it can be explained.
    """
    if not isinstance(payload, dict):
        return
    if payload.get("code") == "NONEXISTENT_VERSION" or payload.get("status") == 426:
        raise Exception(
            f"LinkedIn rejected API version {LINKEDIN_API_VERSION} as inactive. "
            "LinkedIn only keeps about 12 months of versions active - set "
            "LINKEDIN_API_VERSION in .env to a recent released YYYYMM (a month that has "
            f"already started, not a future one) and restart. Raw response: {payload}"
        )


def is_configured():
    """True once real credentials are in .env - the Connections page uses this to
    explain why the Connect button will not work yet instead of failing at LinkedIn."""
    return bool(
        LINKEDIN_CLIENT_ID
        and LINKEDIN_CLIENT_SECRET
        and not LINKEDIN_CLIENT_ID.startswith("your_")
    )


def generate_state():
    """CSRF token round-tripped through the OAuth dialog. LinkedIn hands it back to
    the callback unchanged, which is how the callback knows the response is ours."""
    return secrets.token_urlsafe(24)


def get_login_url(state=None):
    params = {
        "response_type": "code",
        "client_id": LINKEDIN_CLIENT_ID,
        "redirect_uri": LINKEDIN_REDIRECT_URI,
        "scope": " ".join(_scopes()),
        "state": state or generate_state(),
    }
    return AUTH_URL + "?" + urlencode(params)


def get_access_token(code):
    """Exchange the callback's code for an access token.

    Returns LinkedIn's raw JSON: access_token, expires_in (~60 days), and
    refresh_token / refresh_token_expires_in only if the app is approved for
    refresh tokens. Callers should check for an "error" key.
    """
    response = requests.post(
        TOKEN_URL,
        data={
            "grant_type": "authorization_code",
            "code": code,
            "client_id": LINKEDIN_CLIENT_ID,
            "client_secret": LINKEDIN_CLIENT_SECRET,
            "redirect_uri": LINKEDIN_REDIRECT_URI,
        },
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        timeout=30,
    )
    return response.json()


def refresh_access_token(refresh_token):
    """Trade a refresh token for a fresh access token. Only works for apps LinkedIn
    has approved for refresh tokens; otherwise the user must reconnect every 60 days."""
    response = requests.post(
        TOKEN_URL,
        data={
            "grant_type": "refresh_token",
            "refresh_token": refresh_token,
            "client_id": LINKEDIN_CLIENT_ID,
            "client_secret": LINKEDIN_CLIENT_SECRET,
        },
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        timeout=30,
    )
    return response.json()


def get_user_profile(access_token):
    """OpenID Connect userinfo: sub (member id), name, picture, email."""
    response = requests.get(
        USERINFO_URL,
        headers={"Authorization": f"Bearer {access_token}"},
        timeout=30,
    )
    return response.json()


def get_author_urn(access_token):
    """The URN a post is attributed to.

    Organization mode is a straight read of the configured Page id; member mode has
    to look the member up, because the numeric id is only available from userinfo.
    """
    if LINKEDIN_AUTHOR_MODE == "organization":
        if not LINKEDIN_ORGANIZATION_ID:
            raise Exception(
                "LINKEDIN_AUTHOR_MODE is 'organization' but LINKEDIN_ORGANIZATION_ID is not set."
            )
        return "urn:li:organization:" + str(LINKEDIN_ORGANIZATION_ID)

    profile = get_user_profile(access_token)
    member_id = profile.get("sub")
    if not member_id:
        raise Exception(f"Could not read LinkedIn profile: {profile}")
    return "urn:li:person:" + member_id


def upload_image(access_token, author_urn, image_path):
    """Register, upload, and return an image URN usable as post media.

    Three calls, in this order, because LinkedIn will not accept image bytes inline:
      1. initializeUpload returns an uploadUrl plus the image URN
      2. PUT the raw bytes to that uploadUrl
      3. hand the URN back for the post body
    """
    init_response = requests.post(
        REST_BASE + "/images?action=initializeUpload",
        headers=_rest_headers(access_token, {"Content-Type": "application/json"}),
        json={"initializeUploadRequest": {"owner": author_urn}},
        timeout=30,
    )
    init_data = init_response.json()
    if "value" not in init_data:
        _check_version_error(init_data)
        raise Exception(f"LinkedIn image upload could not be initialized: {init_data}")

    upload_url = init_data["value"]["uploadUrl"]
    image_urn = init_data["value"]["image"]

    with open(image_path, "rb") as image_file:
        upload_response = requests.put(
            upload_url,
            data=image_file.read(),
            headers={"Authorization": f"Bearer {access_token}"},
            timeout=120,
        )

    if upload_response.status_code not in (200, 201):
        raise Exception(
            f"LinkedIn image upload failed ({upload_response.status_code}): {upload_response.text}"
        )

    return image_urn


def publish_post(access_token, author_urn, text, image_path=None):
    """Publish a post, optionally with a single image. Returns the post URN.

    LinkedIn returns the URN in the x-restli-id response header rather than the body,
    which is empty on success.
    """
    body = {
        "author": author_urn,
        "commentary": text,
        "visibility": "PUBLIC",
        "distribution": {
            "feedDistribution": "MAIN_FEED",
            "targetEntities": [],
            "thirdPartyDistributionChannels": [],
        },
        "lifecycleState": "PUBLISHED",
        "isReshareDisabledByAuthor": False,
    }

    if image_path:
        image_urn = upload_image(access_token, author_urn, image_path)
        body["content"] = {
            "media": {
                "id": image_urn,
                "title": os.path.basename(image_path),
            }
        }

    response = requests.post(
        REST_BASE + "/posts",
        headers=_rest_headers(access_token, {"Content-Type": "application/json"}),
        json=body,
        timeout=60,
    )

    if response.status_code not in (200, 201):
        try:
            payload = response.json()
        except ValueError:
            payload = {}
        _check_version_error(payload)
        detail = payload.get("message", response.text) if payload else response.text
        raise Exception(f"LinkedIn API error ({response.status_code}): {detail}")

    return response.headers.get("x-restli-id") or response.headers.get("X-RestLi-Id")


def post_url_for(post_urn):
    """Browser URL for a post URN, for the 'View post' link in the dashboard."""
    if not post_urn:
        return "https://www.linkedin.com/feed/"
    return f"https://www.linkedin.com/feed/update/{post_urn}/"
