"""YouTube OAuth and Data API v3: resumable uploads and scheduled publishing.

YouTube does the scheduling itself: a video uploaded as private with a publishAt time is
made public by YouTube when that time arrives, whether or not this app is running.
"""

import json
import mimetypes
import os
import secrets
import time
from datetime import datetime, timedelta
from urllib.parse import urlencode

import requests

from config import YOUTUBE_CLIENT_ID, YOUTUBE_CLIENT_SECRET, YOUTUBE_REDIRECT_URI
from db import get_connection, save_connection

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
API_URL = "https://www.googleapis.com/youtube/v3"
UPLOAD_URL = "https://www.googleapis.com/upload/youtube/v3"

# youtube.upload alone cannot change a video afterwards, which rescheduling and
# cancelling need.
SCOPE = "https://www.googleapis.com/auth/youtube"

CHUNK_SIZE = 8 * 1024 * 1024  # must be a multiple of 256 KB
RETRY_STATUSES = (500, 502, 503, 504)
MAX_ATTEMPTS = 8  # with doubling waits, rides out about two minutes offline

DEFAULT_CATEGORY_ID = "22"  # People & Blogs, YouTube's own default


class YouTubeError(Exception):
    """A failure with a message fit to show the user."""


class SessionExpired(YouTubeError):
    """The resumable session is gone; the upload has to start over."""


class VideoNotFound(YouTubeError):
    pass


class AlreadyPublic(YouTubeError):
    pass


# --- OAuth ---

def is_configured():
    return bool(YOUTUBE_CLIENT_ID and not YOUTUBE_CLIENT_ID.startswith("your_")
                and YOUTUBE_CLIENT_SECRET)


def generate_state():
    return secrets.token_urlsafe(24)


def get_login_url(state):
    return AUTH_URL + "?" + urlencode({
        "response_type": "code",
        "client_id": YOUTUBE_CLIENT_ID,
        "redirect_uri": YOUTUBE_REDIRECT_URI,
        "scope": SCOPE,
        "state": state,
        # Both are needed for Google to return a refresh token on every connect,
        # not only on the first one.
        "access_type": "offline",
        "prompt": "consent",
    })


def _token_request(payload):
    try:
        response = requests.post(TOKEN_URL, timeout=30, data=dict(
            payload, client_id=YOUTUBE_CLIENT_ID, client_secret=YOUTUBE_CLIENT_SECRET))
        return response.json()
    except (requests.RequestException, ValueError):
        raise YouTubeError("Could not reach Google to sign in. Check the internet connection.")


def exchange_code(code):
    return _token_request({"grant_type": "authorization_code", "code": code,
                           "redirect_uri": YOUTUBE_REDIRECT_URI})


def get_access_token():
    """A usable access token, renewed first if it is about to expire."""
    connection = get_connection("youtube")
    if not connection:
        raise YouTubeError("YouTube is not connected. Connect it on the Connections page.")

    if connection.expires_at and connection.expires_at > datetime.utcnow() + timedelta(minutes=5):
        return connection.access_token

    refreshed = _token_request({"grant_type": "refresh_token",
                                "refresh_token": connection.refresh_token})
    if refreshed.get("error") == "invalid_grant":
        raise YouTubeError("The YouTube login has expired or was revoked. "
                           "Reconnect YouTube on the Connections page.")
    token = refreshed.get("access_token")
    if not token:
        raise YouTubeError("Could not renew the YouTube login: "
                           f"{refreshed.get('error_description') or refreshed.get('error')}")

    save_connection("youtube", connection.page_id, token,
                    refresh_token=refreshed.get("refresh_token"),
                    expires_in=refreshed.get("expires_in"))
    return token


# --- Requests ---

def _error_text(response):
    try:
        error = response.json()["error"]
        reason = (error.get("errors") or [{}])[0].get("reason")
        return f"{error.get('message')}" + (f" ({reason})" if reason else "")
    except (ValueError, KeyError, TypeError, AttributeError):
        return f"HTTP {response.status_code}"


def _call(method, url, token=None, **kwargs):
    """One API call. Raises YouTubeError with YouTube's own explanation on failure."""
    headers = dict(kwargs.pop("headers", {}),
                   Authorization=f"Bearer {token or get_access_token()}")
    try:
        response = requests.request(method, url, headers=headers, timeout=120, **kwargs)
    except requests.RequestException:
        raise YouTubeError("Could not reach YouTube. Check the internet connection.")
    if not response.ok:
        raise YouTubeError(f"YouTube refused the request: {_error_text(response)}")
    return response


def get_channel(access_token):
    """The connected account's channel as (id, title), or None if it has no channel."""
    items = _call("GET", f"{API_URL}/channels", token=access_token,
                  params={"part": "snippet", "mine": "true"}).json().get("items")
    return (items[0]["id"], items[0]["snippet"]["title"]) if items else None


# --- Resumable upload ---

def _rfc3339(utc_naive):
    return utc_naive.strftime("%Y-%m-%dT%H:%M:%SZ")


def start_session(upload):
    """Register the video's details with YouTube and return the URL to send bytes to."""
    body = {
        "snippet": {
            "title": upload.title,
            "description": upload.description or "",
            "tags": [t.strip() for t in (upload.tags or "").split(",") if t.strip()],
            "categoryId": DEFAULT_CATEGORY_ID,
        },
        "status": {
            "privacyStatus": "private",  # publishAt is only accepted on a private video
            "publishAt": _rfc3339(upload.publish_at),
            "selfDeclaredMadeForKids": bool(upload.made_for_kids),
        },
    }
    response = _call(
        "POST", f"{UPLOAD_URL}/videos",
        params={"uploadType": "resumable", "part": "snippet,status"},
        headers={
            "Content-Type": "application/json; charset=UTF-8",
            "X-Upload-Content-Length": str(upload.file_size),
            "X-Upload-Content-Type": mimetypes.guess_type(upload.file_path)[0] or "video/*",
        },
        data=json.dumps(body).encode("utf-8"),
    )
    location = response.headers.get("Location")
    if not location:
        raise YouTubeError("YouTube did not return an upload address.")
    return location


def _put(session_url, content_range, data=b""):
    """PUT to the session. Returns (next_byte, None) or (None, finished video)."""
    # YouTube answers 308 to mean "keep going", so it must not be treated as a redirect.
    response = requests.put(
        session_url, data=data, timeout=300, allow_redirects=False,
        headers={"Authorization": f"Bearer {get_access_token()}",
                 "Content-Length": str(len(data)), "Content-Range": content_range},
    )
    if response.status_code == 308:
        received = response.headers.get("Range")  # "bytes=0-524287"; absent means none
        return (int(received.rsplit("-", 1)[1]) + 1 if received else 0), None
    if response.status_code in (200, 201):
        return None, response.json()
    if response.status_code in (404, 410):
        raise SessionExpired("The upload session expired.")
    if response.status_code in RETRY_STATUSES:
        raise requests.ConnectionError("temporary server error")
    raise YouTubeError(f"YouTube rejected the upload: {_error_text(response)}")


def query_session(session_url, total):
    """How far an upload got: (next_byte, None), or (None, video) if it had finished."""
    return _retrying(lambda: _put(session_url, f"bytes */{total}"), lambda: None)


def _retrying(action, before_attempt):
    for attempt in range(MAX_ATTEMPTS):
        before_attempt()
        try:
            return action()
        except requests.RequestException:
            if attempt + 1 < MAX_ATTEMPTS:
                time.sleep(2 ** attempt)
    raise YouTubeError("Lost the connection to YouTube. Retry to continue the upload.")


def send_file(session_url, file_path, offset, on_progress):
    """Send the file from `offset`, returning the finished video resource.

    on_progress(bytes_sent) runs before every attempt; it may raise to stop the upload.
    """
    total = os.path.getsize(file_path)
    position = {"next": offset}

    with open(file_path, "rb") as f:
        def send_next(resync=[False]):
            # After a dropped connection there is no telling how much arrived, so ask.
            if resync[0]:
                next_byte, video = _put(session_url, f"bytes */{total}")
                if video:
                    return video
                position["next"] = next_byte
            resync[0] = True
            f.seek(position["next"])
            chunk = f.read(CHUNK_SIZE)
            last = position["next"] + len(chunk) - 1
            next_byte, video = _put(session_url, f"bytes {position['next']}-{last}/{total}", chunk)
            resync[0] = False
            if video:
                return video
            position["next"] = next_byte
            return None

        while True:
            video = _retrying(send_next, lambda: on_progress(position["next"]))
            if video:
                return video


def set_thumbnail(video_id, image_path):
    with open(image_path, "rb") as f:
        _call("POST", f"{UPLOAD_URL}/thumbnails/set",
              params={"videoId": video_id, "uploadType": "media"},
              headers={"Content-Type": mimetypes.guess_type(image_path)[0] or "image/jpeg"},
              data=f.read())


# --- Managing an uploaded video ---

def get_statuses(video_ids):
    """Map video id -> status resource. Deleted videos are simply missing."""
    found = {}
    for i in range(0, len(video_ids), 50):
        response = _call("GET", f"{API_URL}/videos",
                         params={"part": "status", "id": ",".join(video_ids[i:i + 50])})
        found.update({v["id"]: v["status"] for v in response.json().get("items", [])})
    return found


def set_schedule(video_id, publish_at):
    """Change the publish time of an uploaded video, or remove it if publish_at is None."""
    current = get_statuses([video_id]).get(video_id)
    if current is None:
        raise VideoNotFound("This video no longer exists on the connected YouTube channel.")
    if current.get("privacyStatus") != "private":
        raise AlreadyPublic("This video is already live on YouTube.")

    # Fields left out of an update are reset to defaults, so send back the existing ones.
    status = {k: current[k] for k in ("embeddable", "license", "publicStatsViewable",
                                      "selfDeclaredMadeForKids", "containsSyntheticMedia")
              if k in current}
    status["privacyStatus"] = "private"
    if publish_at:
        status["publishAt"] = _rfc3339(publish_at)

    updated = _call("PUT", f"{API_URL}/videos", params={"part": "status"},
                    json={"id": video_id, "status": status}).json().get("status", {})
    if not publish_at and updated.get("publishAt"):
        raise YouTubeError("YouTube kept the schedule. Remove it in YouTube Studio instead.")


def delete_video(video_id):
    _call("DELETE", f"{API_URL}/videos", params={"id": video_id})


def video_url(video_id):
    return f"https://youtu.be/{video_id}"


def studio_url(video_id):
    return f"https://studio.youtube.com/video/{video_id}/edit"
