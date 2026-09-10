import json

from db import get_connection, mark_content_item_published, log_event, save_connection
from services.facebook_service import publish_post as facebook_publish_post
from services import linkedin_service, x_service, threads_service


def _compose_message(item):
    """Build the text body from the item's saved publish flags.

    Shared by every platform: the hook is only prepended when it isn't already burned
    into the image, and the post text is included unless the user turned it off.
    """
    message = ""
    if item.publish_include_hook and item.hook_content:
        message += item.hook_content + "\n\n"
    if item.publish_include_text:
        message += json.loads(item.content).get("text", "")
    return message.strip()


def _resolve_image_path(item):
    """The image to attach, or None. Prefers the hook-burned-in version when that's
    the mode the user picked."""
    if not item.publish_include_image:
        return None
    if item.hook_on_image and item.final_image_path:
        return item.final_image_path
    return item.image_path


# --- Facebook ---

def post_to_facebook(message, image_path=None):
    """Post to the connected Facebook page. Returns the published post ID."""
    connection = get_connection("facebook")
    if not connection:
        raise Exception("Facebook is not connected.")

    result = facebook_publish_post(connection.page_id, connection.access_token, message, image_path)

    if "error" in result:
        raise Exception(result["error"].get("message", "Unknown Facebook API error"))

    return result.get("post_id") or result.get("id")


def publish_facebook_item(item):
    """Publish an approved facebook_post content item using its saved publish flags."""
    try:
        result = post_to_facebook(_compose_message(item), _resolve_image_path(item))
        post_url = f"https://www.facebook.com/{result}"

        mark_content_item_published(item.id)
        log_event(item.job_id, "facebook_publish", "success", f"Post ID: {result} — {post_url}")
        return post_url
    except Exception as e:
        log_event(item.job_id, "facebook_publish", "failed", str(e))
        raise


# --- LinkedIn ---

def post_to_linkedin(message, image_path=None):
    """Post to the connected LinkedIn account. Returns the post URN."""
    connection = get_connection("linkedin")
    if not connection:
        raise Exception("LinkedIn is not connected.")

    return linkedin_service.publish_post(
        connection.access_token,
        connection.page_id,  # the author URN saved at connect time
        message,
        image_path,
    )


def publish_linkedin_item(item):
    """Publish an approved linkedin_post content item using its saved publish flags."""
    try:
        post_urn = post_to_linkedin(_compose_message(item), _resolve_image_path(item))
        post_url = linkedin_service.post_url_for(post_urn)

        mark_content_item_published(item.id)
        log_event(item.job_id, "linkedin_publish", "success", f"Post URN: {post_urn} — {post_url}")
        return post_url
    except Exception as e:
        log_event(item.job_id, "linkedin_publish", "failed", str(e))
        raise


# --- X (Twitter) ---

def _x_access_token(connection):
    """A usable X access token, refreshing first if the stored one has expired.

    X access tokens last about two hours, which is far shorter than a scheduled post's
    lead time, so refreshing on demand is the difference between scheduling working and
    silently failing overnight. X rotates refresh tokens, so the new one is saved too.
    """
    from datetime import datetime

    still_valid = not connection.expires_at or connection.expires_at > datetime.utcnow()
    if still_valid:
        return connection.access_token

    if not connection.refresh_token:
        raise Exception(
            "The X connection has expired and there is no refresh token to renew it. "
            "Reconnect X on the Connections page."
        )

    refreshed = x_service.refresh_access_token(connection.refresh_token)
    access_token = refreshed.get("access_token")
    if not access_token:
        raise Exception(f"Could not refresh the X token: {refreshed}")

    save_connection(
        "x",
        connection.page_id,
        access_token,
        refresh_token=refreshed.get("refresh_token") or connection.refresh_token,
        expires_in=refreshed.get("expires_in"),
        account_name=connection.account_name,
    )
    return access_token


def post_to_x(message, image_path=None):
    """Post to the connected X account. Returns (tweet_id, username)."""
    connection = get_connection("x")
    if not connection:
        raise Exception("X is not connected.")

    access_token = _x_access_token(connection)
    tweet_id = x_service.publish_post(access_token, message, image_path)
    username = (connection.account_name or "").lstrip("@") or None
    return tweet_id, username


def publish_x_item(item):
    """Publish an approved x_post content item using its saved publish flags."""
    try:
        tweet_id, username = post_to_x(_compose_message(item), _resolve_image_path(item))
        post_url = x_service.post_url_for(tweet_id, username)

        mark_content_item_published(item.id)
        log_event(item.job_id, "x_publish", "success", f"Tweet ID: {tweet_id} — {post_url}")
        return post_url
    except Exception as e:
        log_event(item.job_id, "x_publish", "failed", str(e))
        raise


# --- Threads ---

def post_to_threads(message, image_path=None):
    """Post to the connected Threads account. Returns (post_id, username)."""
    connection = get_connection("threads")
    if not connection:
        raise Exception("Threads is not connected.")

    post_id = threads_service.publish_post(
        connection.access_token, connection.page_id, message, image_path
    )
    username = (connection.account_name or "").lstrip("@") or None
    return post_id, username


def publish_threads_item(item):
    """Publish an approved threads_post content item using its saved publish flags."""
    try:
        image_path = _resolve_image_path(item)
        post_id, username = post_to_threads(_compose_message(item), image_path)
        post_url = threads_service.post_url_for(post_id, username)

        # Threads fetches images by URL rather than accepting bytes, so an image the
        # user asked for can be silently dropped. Say so in the log rather than letting
        # a text-only post look like a complete success.
        note = ""
        if image_path and not threads_service.public_image_url(image_path):
            note = " (posted without the image: PUBLIC_MEDIA_BASE_URL is not set)"

        mark_content_item_published(item.id)
        log_event(item.job_id, "threads_publish", "success",
                  f"Post ID: {post_id} — {post_url}{note}")
        return post_url
    except Exception as e:
        log_event(item.job_id, "threads_publish", "failed", str(e))
        raise


# Every content_type that can actually be pushed to a live platform, and the function
# that does it. The dashboard shows a Publish button only for types listed here, and
# the scheduler only auto-publishes these - so adding a platform means adding one entry
# rather than touching the UI and the scheduler separately.
PUBLISHERS = {
    "facebook_post": publish_facebook_item,
    "linkedin_post": publish_linkedin_item,
    "x_post": publish_x_item,
    "threads_post": publish_threads_item,
}

# The platform key in the `connections` table backing each content_type.
PUBLISH_PLATFORMS = {
    "facebook_post": "facebook",
    "linkedin_post": "linkedin",
    "x_post": "x",
    "threads_post": "threads",
}


def publish_item(item):
    """Publish any supported content item, dispatching on its content_type."""
    publisher = PUBLISHERS.get(item.content_type)
    if not publisher:
        raise Exception(f"No publisher implemented for {item.content_type}.")
    return publisher(item)


def is_platform_connected(content_type):
    """Whether the account behind this content_type has been connected yet."""
    platform = PUBLISH_PLATFORMS.get(content_type)
    return bool(platform and get_connection(platform))
