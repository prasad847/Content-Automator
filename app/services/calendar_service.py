"""Everything with a date on it - scheduled, published or failed - in one shape, so the
calendar does not need to know which table a post came from.

All times here are naive local time, the way content_items.scheduled_at is stored.
"""

import json
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from db import get_dated_content_items, get_youtube_uploads
from services.publisher_service import PUBLISHERS
from services.youtube_upload_worker import to_local

YOUTUBE_VIDEO = "youtube_video"

PLATFORM_LABELS = {
    "facebook_post": "Facebook",
    "linkedin_post": "LinkedIn",
    "x_post": "X",
    "threads_post": "Threads",
    YOUTUBE_VIDEO: "YouTube",
    "reel_idea": "Instagram Reels",
    "youtube_idea": "YouTube idea",
    "news_article": "News Article",
}

PLATFORM_COLORS = {
    "facebook_post": "#1877F2",
    "linkedin_post": "#0A4F96",  # darker than the brand blue, to tell it from Facebook
    "x_post": "#111111",
    "threads_post": "#7C3AED",
    YOUTUBE_VIDEO: "#E00000",
    "reel_idea": "#C13584",
    "youtube_idea": "#E00000",
    "news_article": "#4B5563",
}

# state -> (icon, label, what it means for the user)
STATES = {
    "scheduled": ("📅", "Scheduled", None),
    "uploading": ("⬆️", "Uploading", "Keep the app running until the upload finishes."),
    "published": ("✅", "Published", None),
    "overdue": ("⚠️", "Overdue", "The scheduled time has passed and this is not confirmed as published. "
                                 "Posts go out only while the app is running, so it may be about to."),
    "failed": ("❌", "Failed", "This was not published. Choose a new time to try again."),
    "manual": ("✋", "Post it yourself", "The app cannot publish this type, so it needs posting by hand. "
                                       "Cancel the schedule once you have posted it."),
    "paused": ("⏸️", "Not approved", "This was changed after it was scheduled, so it will not go out. "
                                     "Approve and schedule it again on the App page."),
}
NEEDS_ATTENTION = ("overdue", "failed", "manual", "paused")

# How long past its time a post may be before it is called overdue. The scheduler polls
# every 30 seconds; YouTube's own publishing can lag by several minutes.
POST_GRACE = timedelta(minutes=2)
YOUTUBE_GRACE = timedelta(minutes=15)


@dataclass
class Event:
    key: str
    platform: str
    state: str
    when: datetime
    title: str
    source: Any  # the ContentItem or YouTubeUpload behind it

    @property
    def needs_attention(self):
        return self.state in NEEDS_ATTENTION


def _content_title(item):
    try:
        data = json.loads(item.content)
    except (TypeError, ValueError):
        return "(no preview)"
    return (data.get("text") or data.get("headline") or data.get("hook")
            or data.get("title") or data.get("seo_title") or "(no preview)")


def content_event(item, now):
    """The calendar entry for a content item, or None if it has no place on one."""
    if item.status == "published":
        when = to_local(item.published_at) if item.published_at else item.scheduled_at
        state = "published"
    elif not item.scheduled_at or item.status == "rejected":
        return None
    else:
        when = item.scheduled_at
        if item.final_status == "failed":
            state = "failed"
        elif item.final_status != "scheduled":
            state = "paused"
        elif when + POST_GRACE >= now:
            state = "scheduled"
        else:
            state = "overdue" if item.content_type in PUBLISHERS else "manual"
    return Event(f"c{item.id}", item.content_type, state, when, _content_title(item), item)


def youtube_event(upload, now):
    if upload.status == "cancelled":
        return None
    when = to_local(upload.publish_at)
    state = {"queued": "uploading"}.get(upload.status, upload.status)
    if state == "scheduled" and when + YOUTUBE_GRACE < now:
        state = "overdue"
    return Event(f"y{upload.id}", YOUTUBE_VIDEO, state, when, upload.title, upload)


def get_events():
    """Every dated post across all platforms, soonest first."""
    now = datetime.now()
    events = [content_event(item, now) for item in get_dated_content_items()]
    events += [youtube_event(upload, now) for upload in get_youtube_uploads()]
    return sorted((e for e in events if e), key=lambda e: e.when)
