"""Print what is and isn't wired up, so a failed publish can be diagnosed in one command.

    python check_setup.py

Covers the three things that actually break: credentials missing from .env, an account
not connected (or its token expired), and the OAuth callback server not running when a
Connect button is clicked.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import requests

from config import OAUTH_SERVER_PORT, PUBLIC_MEDIA_BASE_URL
from db import connection_status
from services import facebook_service, linkedin_service, x_service, threads_service

PLATFORMS = [
    ("facebook", "Facebook", facebook_service),
    ("linkedin", "LinkedIn", linkedin_service),
    ("x", "X (Twitter)", x_service),
    ("threads", "Threads", threads_service),
]


def main():
    print()
    print("Platform         Credentials   Connected   Account")
    print("-" * 66)

    for key, label, service in PLATFORMS:
        configured = service.is_configured()
        status = connection_status(key)

        if status["connected"] and status["expired"]:
            connected = "EXPIRED"
        elif status["connected"]:
            connected = "yes"
        else:
            connected = "no"

        account = status["account_name"] or status["page_id"] or "-"
        print(f"{label:16} {'set' if configured else 'MISSING':13} {connected:11} {account}")

    print()

    # The callback server only matters while connecting, but a Connect button that leads
    # to a dead localhost is the most common way this looks broken.
    try:
        response = requests.get(f"http://localhost:{OAUTH_SERVER_PORT}/health", timeout=3)
        server = "running" if response.ok else f"responded {response.status_code}"
    except requests.RequestException:
        server = "NOT RUNNING - start it with: python run_oauth_server.py"
    print(f"OAuth callback server (port {OAUTH_SERVER_PORT}): {server}")

    print(f"Public media base URL: {_media_status()}")
    print()


def _media_status():
    """Describe whether Threads will actually be able to fetch a generated image.

    A wrong base URL fails quietly - Threads simply can't fetch the image and the post
    goes out as text - so this fetches a real generated file rather than only reporting
    whether the setting is non-empty.
    """
    if not PUBLIC_MEDIA_BASE_URL:
        return "not set - Threads will post text only"

    images_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "generated_images")
    candidates = [f for f in os.listdir(images_dir)] if os.path.isdir(images_dir) else []
    if not candidates:
        return f"{PUBLIC_MEDIA_BASE_URL} (no generated images yet to test with)"

    url = f"{PUBLIC_MEDIA_BASE_URL}/{candidates[0]}"
    try:
        response = requests.get(url, timeout=10)
    except requests.RequestException as e:
        return f"{PUBLIC_MEDIA_BASE_URL} - UNREACHABLE ({e.__class__.__name__})"

    if response.ok and response.headers.get("content-type", "").startswith("image/"):
        return f"{PUBLIC_MEDIA_BASE_URL} - reachable, images serving correctly"
    return f"{PUBLIC_MEDIA_BASE_URL} - returned {response.status_code} for {url}"


if __name__ == "__main__":
    main()
