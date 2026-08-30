import json

from db import get_connection, mark_content_item_published, log_event
from services.facebook_service import publish_post as facebook_publish_post
from services import linkedin_service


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


# Every content_type that can actually be pushed to a live platform, and the function
# that does it. The dashboard shows a Publish button only for types listed here, and
# the scheduler only auto-publishes these - so adding a platform means adding one entry
# rather than touching the UI and the scheduler separately.
PUBLISHERS = {
    "facebook_post": publish_facebook_item,
    "linkedin_post": publish_linkedin_item,
}

# The platform key in the `connections` table backing each content_type.
PUBLISH_PLATFORMS = {
    "facebook_post": "facebook",
    "linkedin_post": "linkedin",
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
