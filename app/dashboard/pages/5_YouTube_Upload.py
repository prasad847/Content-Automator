import sys
import os
import shutil
import uuid
from datetime import datetime, timedelta

sys.path.append(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

import streamlit as st

from db import connection_status, create_youtube_upload, get_youtube_uploads
from services import youtube_service, youtube_upload_worker as worker

css_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "style.css")
if os.path.exists(css_path):
    with open(css_path) as f:
        st.markdown(f"<style>{f.read()}</style>", unsafe_allow_html=True)

VIDEO_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                         "uploaded_videos")
os.makedirs(VIDEO_DIR, exist_ok=True)

VIDEO_EXTENSIONS = ["mp4", "mov", "m4v", "avi", "mkv", "webm"]
MAX_VIDEO_MB = 2048
MAX_THUMBNAIL_MB = 50

STATUS_LABELS = {
    "queued": "⏳ Waiting to upload",
    "uploading": "⬆️ Uploading to YouTube",
    "scheduled": "📅 Scheduled",
    "published": "✅ Published",
    "failed": "❌ Failed",
    "cancelled": "🚫 Cancelled",
}


def timezone_label():
    offset = datetime.now().astimezone().strftime("%z")
    return f"UTC{offset[:3]}:{offset[3:]}"


def default_time():
    """The next full hour that leaves a comfortable lead."""
    return (datetime.now() + timedelta(hours=2)).replace(minute=0, second=0, microsecond=0)


def save_file(uploaded_file):
    extension = os.path.splitext(uploaded_file.name)[1].lower()
    path = os.path.join(VIDEO_DIR, f"youtube_{uuid.uuid4().hex}{extension}")
    uploaded_file.seek(0)
    with open(path, "wb") as f:
        shutil.copyfileobj(uploaded_file, f, 1024 * 1024)
    return path


def find_problems(video, title, description, tags, made_for_kids, publish_at):
    problems = []
    if video is None:
        problems.append("Choose a video file.")
    if not title.strip():
        problems.append("Add a title.")
    if any(c in title + description for c in "<>"):
        problems.append("YouTube does not allow < or > in the title or description.")
    # YouTube counts the quotes it puts around tags containing spaces.
    tag_list = [t.strip() for t in tags.split(",") if t.strip()]
    if len(",".join(f'"{t}"' if " " in t else t for t in tag_list)) > 500:
        problems.append("Tags are too long. YouTube allows 500 characters in total.")
    if made_for_kids is None:
        problems.append("Say whether the video is made for kids.")
    if publish_at is None or publish_at < datetime.now() + worker.MIN_LEAD:
        problems.append("Choose a time at least 30 minutes from now, so the upload can finish first.")
    return problems


def render_form():
    # Changing the key suffix is what empties the form after a successful submit.
    n = st.session_state.setdefault("yt_form_number", 0)
    if st.session_state.pop("yt_queued", False):
        st.success("Video queued. It uploads in the background, so you can leave this page, "
                   "but keep the app running until it shows Scheduled.")

    with st.form(f"yt_form_{n}"):
        video = st.file_uploader("Video", type=VIDEO_EXTENSIONS, max_upload_size=MAX_VIDEO_MB,
                                 key=f"yt_video_{n}")
        title = st.text_input("Title", max_chars=100, key=f"yt_title_{n}")
        description = st.text_area("Description", max_chars=5000, height=160, key=f"yt_desc_{n}")
        tags = st.text_input("Tags (optional, separated by commas)", key=f"yt_tags_{n}")
        thumbnail = st.file_uploader("Thumbnail (optional)", type=["jpg", "jpeg", "png"],
                                     max_upload_size=MAX_THUMBNAIL_MB, key=f"yt_thumb_{n}",
                                     help="YouTube requires a phone-verified channel for this.")
        kids = st.radio("Is this video made for kids?", ["No", "Yes"], index=None, horizontal=True,
                        key=f"yt_kids_{n}", help="YouTube requires an answer for every video.")
        publish_at = st.datetime_input(f"Publish at ({timezone_label()})", value=default_time(),
                                       key=f"yt_time_{n}")
        st.caption("For large files, leave extra time. If the upload finishes after the publish "
                   "time, the video goes live as soon as it finishes.")
        submitted = st.form_submit_button("Schedule", type="primary")

    if not submitted:
        return
    problems = find_problems(video, title, description, tags, kids, publish_at)
    if problems:
        for problem in problems:
            st.error(problem)
        return

    with st.spinner("Saving the video..."):
        create_youtube_upload(
            file_path=save_file(video),
            original_name=video.name,
            file_size=video.size,
            thumbnail_path=save_file(thumbnail) if thumbnail else None,
            title=title.strip(),
            description=description,
            tags=tags,
            made_for_kids=(kids == "Yes"),
            publish_at=worker.to_utc(publish_at),
        )
    st.session_state["yt_form_number"] = n + 1
    st.session_state["yt_queued"] = True
    st.rerun()


def run_action(action, *args, **kwargs):
    """Run a button's action, then redraw the list or show why it failed."""
    try:
        action(*args, **kwargs)
    except youtube_service.YouTubeError as e:
        st.error(str(e))
        return
    st.rerun(scope="fragment")


def render_upload(upload):
    local_time = worker.to_local(upload.publish_at)
    with st.container(border=True):
        left, right = st.columns([3, 2])
        with left:
            st.text(upload.title)
            st.caption(f"{upload.original_name} · {upload.file_size / 1024 / 1024:.1f} MB")
        with right:
            st.write(STATUS_LABELS.get(upload.status, upload.status))
            if upload.status != "cancelled":
                st.caption(local_time.strftime("%b %d, %Y — %I:%M %p"))

        if upload.status == "uploading":
            fraction = min((upload.bytes_sent or 0) / max(upload.file_size, 1), 1.0)
            st.progress(fraction, text=f"{fraction:.0%}")
        if upload.error_message:
            (st.warning if upload.status == "scheduled" else st.error)(upload.error_message)
        if upload.status == "cancelled" and upload.video_id:
            st.caption("The video is still on YouTube, visible only to you.")

        actions = st.columns(4)
        if upload.video_id:
            url = (youtube_service.video_url if upload.status == "published"
                   else youtube_service.studio_url)(upload.video_id)
            actions[0].link_button("Open on YouTube", url, use_container_width=True)

        if upload.status != "published":
            label = "Try again" if upload.status == "failed" else (
                "Schedule again" if upload.status == "cancelled" else "Change time")
            with actions[1].popover(label, use_container_width=True):
                lead = worker.minimum_lead(upload)
                usable = local_time >= datetime.now() + lead
                new_time = st.datetime_input(f"Publish at ({timezone_label()})",
                                             value=local_time if usable else default_time(),
                                             key=f"yt_new_time_{upload.id}")
                if upload.status == "uploading":
                    st.caption("Changing the time restarts the upload.")
                if st.button("Save", key=f"yt_save_time_{upload.id}", type="primary"):
                    if new_time is None or new_time < datetime.now() + lead:
                        st.error(f"Choose a time at least {int(lead.total_seconds() // 60)} "
                                 "minutes from now.")
                    else:
                        run_action(worker.reschedule, upload.id, worker.to_utc(new_time))

        if upload.status in ("queued", "uploading", "scheduled"):
            if actions[2].button("Cancel", key=f"yt_cancel_{upload.id}", use_container_width=True):
                run_action(worker.cancel, upload.id)
        else:
            with actions[2].popover("Remove", use_container_width=True):
                st.caption("Removes it from this list and deletes our copy of the file.")
                also_delete = False
                if upload.video_id and upload.status != "published":
                    also_delete = st.checkbox("Also delete the video from YouTube permanently",
                                              key=f"yt_delete_{upload.id}")
                if st.button("Remove", key=f"yt_remove_{upload.id}", type="primary"):
                    run_action(worker.remove, upload.id, delete_from_youtube=also_delete)


@st.fragment(run_every=5)
def render_uploads():
    uploads = get_youtube_uploads()
    if not uploads:
        st.caption("No videos yet.")
    active = [u for u in uploads if u.status not in ("published", "cancelled")]
    finished = [u for u in uploads if u.status in ("published", "cancelled")]
    for upload in active + finished[::-1]:
        render_upload(upload)


st.title("YouTube Upload")
st.caption("Upload a finished video and choose when YouTube should publish it.")

connection = connection_status("youtube")
if connection["connected"]:
    st.caption(f"Publishing to **{connection['account_name']}**")
    render_form()
else:
    st.warning("Connect your YouTube channel on the Connections page first.")

st.subheader("Your videos")
render_uploads()
