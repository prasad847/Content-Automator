import requests
from urllib.parse import urlencode
from config import FACEBOOK_APP_ID, FACEBOOK_APP_SECRET, REDIRECT_URI, GRAPH_VERSION


def is_configured():
    """True once real credentials are in .env - the Connections page uses this to
    explain why the Connect button will not work yet instead of failing at Facebook."""
    return bool(
        FACEBOOK_APP_ID
        and FACEBOOK_APP_SECRET
        and not FACEBOOK_APP_ID.startswith("your_")
    )


def get_login_url():
    params = {
        "client_id": FACEBOOK_APP_ID,
        "redirect_uri": REDIRECT_URI,
        "response_type": "code",
        "scope": "public_profile,pages_show_list,pages_manage_posts"
    }

    return (
        f"https://www.facebook.com/{GRAPH_VERSION}/dialog/oauth?"
        + urlencode(params)
    )

def get_access_token(code):
    url = f"https://graph.facebook.com/{GRAPH_VERSION}/oauth/access_token"

    params = {
        "client_id": FACEBOOK_APP_ID,
        "client_secret": FACEBOOK_APP_SECRET,
        "redirect_uri": REDIRECT_URI,
        "code": code
    }

    response = requests.get(url, params=params)

    return response.json()


def exchange_for_long_lived_token(short_lived_token):
    """Trade the ~1-hour user token from the OAuth code for a ~60-day one.

    This matters because Page tokens inherit the lifetime of the user token they were
    derived from: fetching Pages with the short-lived token yields Page tokens that
    stop working within the hour, whereas Page tokens derived from a long-lived user
    token do not expire at all.
    """
    url = f"https://graph.facebook.com/{GRAPH_VERSION}/oauth/access_token"

    params = {
        "grant_type": "fb_exchange_token",
        "client_id": FACEBOOK_APP_ID,
        "client_secret": FACEBOOK_APP_SECRET,
        "fb_exchange_token": short_lived_token,
    }

    response = requests.get(url, params=params)

    return response.json()


def get_user_profile(access_token):

    url = f"https://graph.facebook.com/me"

    params = {
        "fields": "id,name",
        "access_token": access_token
    }

    response = requests.get(url, params=params)

    return response.json()


def get_pages(access_token):

    url = "https://graph.facebook.com/me/accounts"

    params = {
        "access_token": access_token
    }

    response = requests.get(url, params=params)

    return response.json()

def publish_post(page_id, page_access_token, message, image_path=None):

    if image_path:
        url = f"https://graph.facebook.com/{GRAPH_VERSION}/{page_id}/photos"

        with open(image_path, "rb") as image_file:
            response = requests.post(
                url,
                data={
                    "caption": message,
                    "access_token": page_access_token
                },
                files={
                    "source": image_file
                }
            )
    else:
        url = f"https://graph.facebook.com/{GRAPH_VERSION}/{page_id}/feed"

        response = requests.post(
            url,
            data={
                "message": message,
                "access_token": page_access_token
            }
        )

    return response.json()