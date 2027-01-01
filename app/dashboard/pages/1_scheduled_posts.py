import sys
import os
from datetime import datetime, timedelta

sys.path.append(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

import streamlit as st
from db import cancel_scheduled_item, get_all_jobs, reschedule_content_item
from services import youtube_service, youtube_upload_worker
from services.calendar_service import (
    PLATFORM_COLORS, PLATFORM_LABELS, STATES, YOUTUBE_VIDEO, get_events,
)
from services.publisher_service import PUBLISHERS, compose_message, resolve_image_path

# The calendar needs the full window width, including most of Streamlit's wide margins.
st.set_page_config(layout="wide")

css_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "style.css")
if os.path.exists(css_path):
    with open(css_path, encoding="utf-8") as f:
        st.markdown(f"<style>{f.read()}</style>", unsafe_allow_html=True)
st.markdown("<style>[data-testid='stMainBlockContainer']{padding: 3.5rem 1.5rem 1rem !important;}</style>",
            unsafe_allow_html=True)

COMPONENT_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "components")


def read_asset(name):
    with open(os.path.join(COMPONENT_DIR, name), encoding="utf-8") as f:
        return f.read()


calendar_view = st.components.v2.component(
    "posts_calendar", html='<div class="cal"></div>',
    css=read_asset("calendar.css"), js=read_asset("calendar.js"),
)


def clock(when):
    return when.strftime("%I:%M %p").lstrip("0")


# ============ Post details ============

def default_new_time(event, lead):
    if event.when > datetime.now() + lead:
        return event.when
    return (datetime.now() + timedelta(hours=2)).replace(minute=0, second=0, microsecond=0)


def render_preview(event):
    source = event.source
    if event.platform == YOUTUBE_VIDEO:
        st.text(source.title)
        if source.description:
            st.text(source.description)
        if source.video_id:
            url = (youtube_service.video_url if event.state == "published"
                   else youtube_service.studio_url)(source.video_id)
            st.link_button("Open on YouTube", url)
        return

    if event.platform in PUBLISHERS:
        # Exactly what gets sent, including which of hook, text and image were chosen.
        st.text(compose_message(source) or event.title)
        image_path = resolve_image_path(source)
        if image_path and os.path.exists(image_path):
            st.image(image_path)
    else:
        st.text(event.title)
    jobs = {job.id: job.file_name for job in get_all_jobs()}
    st.caption(f"Caption {source.item_index} from job #{source.job_id} — "
               f"{jobs.get(source.job_id, 'unknown file')}")


def change_time(event, new_time):
    """Returns an error message, or None once the new time is saved."""
    if event.platform == YOUTUBE_VIDEO:
        try:
            youtube_upload_worker.reschedule(event.source.id, youtube_upload_worker.to_utc(new_time))
        except youtube_service.YouTubeError as e:
            return str(e)
    elif not reschedule_content_item(event.source.id, new_time):
        return "This post changed in the meantime. Close this window to see where it stands."
    return None


def cancel_event(event):
    if event.platform == YOUTUBE_VIDEO:
        try:
            youtube_upload_worker.cancel(event.source.id)
        except youtube_service.YouTubeError as e:
            return str(e)
    elif not cancel_scheduled_item(event.source.id):
        return "This post changed in the meantime. Close this window to see where it stands."
    return None


@st.dialog("Post details")
def show_details(event):
    icon, label, meaning = STATES[event.state]
    st.markdown(f"**{PLATFORM_LABELS.get(event.platform, event.platform)}** · {icon} {label}")
    st.write(event.when.strftime("%A, %b %d, %Y — ") + clock(event.when))
    if meaning:
        st.caption(meaning)
    if event.state == "scheduled" and event.platform != YOUTUBE_VIDEO and event.platform not in PUBLISHERS:
        st.caption("The app cannot publish this type, so this is a reminder to post it yourself.")
    if event.source.error_message and event.state != "published":
        st.error(event.source.error_message)

    with st.container(border=True, height=260):
        render_preview(event)

    if event.state in ("published", "paused"):
        return

    lead = (youtube_upload_worker.minimum_lead(event.source) if event.platform == YOUTUBE_VIDEO
            else timedelta(0))
    new_time = st.datetime_input("Publish at", value=default_new_time(event, lead),
                                 key=f"cal_time_{event.key}")
    if event.state == "uploading":
        st.caption("Changing the time restarts the upload.")

    save_col, cancel_col = st.columns(2)
    error = None
    if save_col.button("Save new time", type="primary", key=f"cal_save_{event.key}",
                       use_container_width=True):
        if new_time is None or new_time <= datetime.now() + lead:
            minutes = int(lead.total_seconds() // 60)
            error = (f"Choose a time at least {minutes} minutes from now." if minutes
                     else "Choose a time in the future.")
        else:
            error = change_time(event, new_time)
            if not error:
                st.rerun()
    if event.state != "failed" and cancel_col.button(
            "Cancel schedule", key=f"cal_cancel_{event.key}", use_container_width=True):
        error = cancel_event(event)
        if not error:
            st.rerun()
    if error:
        st.error(error)


# ============ Calendar ============

def timezone_label():
    offset = datetime.now().astimezone().strftime("%z")
    return f"GMT{offset[:3]}:{offset[3:]}"


def calendar_data(events):
    """The events as plain values for components/calendar.js."""
    platforms = [p for p in PLATFORM_LABELS if any(e.platform == p for e in events)]
    return {
        "now": datetime.now().isoformat(timespec="seconds"),
        "timezone": timezone_label(),
        "platforms": [{"id": p, "label": PLATFORM_LABELS[p], "color": PLATFORM_COLORS[p]}
                      for p in platforms],
        "statuses": [{"icon": icon, "label": label} for icon, label, _ in STATES.values()],
        "events": [{
            "key": e.key,
            "platform": e.platform,
            "label": PLATFORM_LABELS.get(e.platform, e.platform),
            "color": PLATFORM_COLORS.get(e.platform, "#4B5563"),
            "state": e.state,
            "icon": STATES[e.state][0],
            "status": STATES[e.state][1],
            "attention": e.needs_attention,
            "at": e.when.isoformat(timespec="seconds"),
            "title": " ".join(e.title.split())[:200],
        } for e in events],
    }


st.title("Scheduled Posts")

events = get_events()
if not events:
    st.info("Nothing scheduled yet. Approve and schedule posts on the App page, or add a video "
            "on the YouTube Upload page.")

result = calendar_view(
    data=calendar_data(events),
    key="posts_calendar",
    on_opened_change=lambda: None,
    on_refreshed_change=lambda: None,  # only there to rerun the page with fresh data
)

if result.opened:
    opened = next((e for e in events if e.key == result.opened), None)
    if opened:
        show_details(opened)
