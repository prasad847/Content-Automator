"""Background worker that sends queued videos to YouTube, plus the actions the dashboard
can take on them (reschedule, cancel, delete).

Runs in its own thread, separate from scheduler_service, so an hour-long upload never
holds up posts to the other platforms.
"""

import os
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone

from db import (
    claim_next_youtube_upload, delete_youtube_upload, get_connection, get_youtube_upload,
    get_youtube_uploads, log_event, update_youtube_upload,
)
from services import youtube_service as youtube

POLL_SECONDS = 5
# Must outlast the slowest single chunk, or a live upload would look abandoned.
STALE_AFTER_SECONDS = 300
DUE_CHECK_SECONDS = 60
ROUTINE_CHECK_SECONDS = 1800

# The upload has to finish before the publish time, or YouTube publishes it late. Once the
# video is on YouTube only the time changes, so a short lead is enough.
MIN_LEAD = timedelta(minutes=30)
MIN_LEAD_UPLOADED = timedelta(minutes=5)

WORKER_ID = uuid.uuid4().hex

_started = False
_lock = threading.Lock()


class _Stopped(Exception):
    """The user cancelled or rescheduled while the file was being sent."""


def to_utc(local_naive):
    return local_naive.astimezone(timezone.utc).replace(tzinfo=None)


def to_local(utc_naive):
    return utc_naive.replace(tzinfo=timezone.utc).astimezone().replace(tzinfo=None)


def minimum_lead(upload):
    return MIN_LEAD_UPLOADED if upload.video_id else MIN_LEAD


def _remove_files(upload):
    for path in (upload.file_path, upload.thumbnail_path):
        if path and os.path.exists(path):
            try:
                os.remove(path)
            except OSError:
                pass  # still open elsewhere on Windows; a leftover file is harmless


# --- Uploading ---

def _set_mine(upload_id, **fields):
    """Write to the row only while this worker still owns it."""
    if not update_youtube_upload(upload_id, only_if_status=["uploading"],
                                 only_if_worker=WORKER_ID, **fields):
        raise _Stopped()


def _send(upload):
    """Get the file onto YouTube, resuming if possible. Returns the video id."""
    channel_id = get_connection("youtube").page_id
    offset, video, session_url = 0, None, upload.session_url

    if session_url and upload.channel_id == channel_id:
        try:
            offset, video = youtube.query_session(session_url, upload.file_size)
        except youtube.SessionExpired:
            session_url = None
            if (upload.bytes_sent or 0) + youtube.CHUNK_SIZE >= upload.file_size:
                # The last chunk may have been accepted without us hearing back.
                _set_mine(upload.id, session_url=None, bytes_sent=0)
                raise youtube.YouTubeError(
                    "The upload was interrupted at the very end and may have finished. Check "
                    "YouTube Studio for this video before retrying, to avoid a duplicate.")
    else:
        session_url = None

    if video:
        return video["id"]

    if upload.publish_at <= datetime.utcnow():
        raise youtube.YouTubeError("The scheduled time passed before the upload finished. "
                                   "Choose a new time.")
    if not os.path.exists(upload.file_path):
        raise youtube.YouTubeError("The video file is missing from disk. Upload it again.")

    if not session_url:
        offset = 0
        session_url = youtube.start_session(upload)
        _set_mine(upload.id, session_url=session_url, channel_id=channel_id, bytes_sent=0)

    video = youtube.send_file(
        session_url, upload.file_path, offset,
        lambda sent: _set_mine(upload.id, bytes_sent=sent, heartbeat_at=datetime.utcnow()),
    )
    return video["id"]


def _unschedule_late_cancel(upload, video_id):
    """The user cancelled (or also removed the row) while the last chunk was in flight, so
    the video reached YouTube with its schedule attached. Take the schedule off."""
    try:
        youtube.set_schedule(video_id, None)
    except youtube.YouTubeError as e:
        message = (f"Could not cancel: the video had already reached YouTube "
                   f"({youtube.studio_url(video_id)}) and may still be published. {e}")
        if upload:
            # Show it as what it still is, which also brings the Cancel button back.
            update_youtube_upload(upload.id, only_if_status=["cancelled"],
                                  status="scheduled", error_message=message)
        log_event(None, "youtube_upload", "failed", message)


def _process(upload):
    if not get_connection("youtube"):
        raise youtube.YouTubeError("YouTube is not connected. Connect it on the Connections page.")

    note = None
    if upload.video_id:
        # Already on YouTube: only the schedule was still to be applied.
        try:
            youtube.set_schedule(upload.video_id, upload.publish_at)
        except youtube.AlreadyPublic:
            pass  # the status check below will record it as published
    else:
        video_id = _send(upload)
        # Saved whatever the row's status is now: losing the id would mean uploading twice.
        update_youtube_upload(upload.id, video_id=video_id, session_url=None,
                              bytes_sent=upload.file_size)
        upload = get_youtube_upload(upload.id)
        if upload is None or upload.status == "cancelled":
            _unschedule_late_cancel(upload, video_id)
            return

    if upload.thumbnail_path and os.path.exists(upload.thumbnail_path):
        try:
            youtube.set_thumbnail(upload.video_id, upload.thumbnail_path)
        except youtube.YouTubeError as e:
            note = f"The video is scheduled, but the thumbnail was not set. {e}"

    _set_mine(upload.id, status="scheduled", error_message=note)
    log_event(None, "youtube_upload", "success",
              f"{upload.title} — scheduled for {to_local(upload.publish_at):%b %d, %Y %I:%M %p} — "
              f"{youtube.video_url(upload.video_id)}")


def _upload_next():
    upload = claim_next_youtube_upload(WORKER_ID, STALE_AFTER_SECONDS)
    if not upload:
        return
    try:
        _process(upload)
    except _Stopped:
        pass
    except Exception as e:
        message = str(e) if isinstance(e, youtube.YouTubeError) else f"Unexpected error: {type(e).__name__}"
        update_youtube_upload(upload.id, only_if_status=["uploading"], only_if_worker=WORKER_ID,
                              status="failed", error_message=message)
        log_event(None, "youtube_upload", "failed", f"{upload.title} — {message}")


# --- Noticing when YouTube publishes ---

def check_published():
    """Compare scheduled rows with YouTube and record what has gone live."""
    connection = get_connection("youtube")
    if not connection:
        return
    # A different channel's private videos are invisible, which would look like deletion.
    uploads = [u for u in get_youtube_uploads(["scheduled"]) if u.channel_id == connection.page_id]
    if not uploads:
        return

    statuses = youtube.get_statuses([u.video_id for u in uploads])
    for upload in uploads:
        status = statuses.get(upload.video_id)
        problem = None
        if status is None:
            if upload.heartbeat_at and upload.heartbeat_at > datetime.utcnow() - timedelta(minutes=10):
                continue  # just uploaded, and may not be listed yet
            problem = "This video was deleted from YouTube. Trying again uploads it again."
            update_youtube_upload(upload.id, only_if_status=["scheduled"],
                                  video_id=None, bytes_sent=0)
        elif status.get("uploadStatus") in ("failed", "rejected"):
            reason = status.get("failureReason") or status.get("rejectionReason") or "no reason given"
            problem = f"YouTube could not process this video ({reason})."
        elif status.get("privacyStatus") != "private":
            if update_youtube_upload(upload.id, only_if_status=["scheduled"], status="published"):
                _remove_files(upload)
                log_event(None, "youtube_publish", "success",
                          f"{upload.title} — {youtube.video_url(upload.video_id)}")
        elif upload.publish_at < datetime.utcnow() - timedelta(hours=24):
            problem = ("YouTube has not made this video public a day after its scheduled time. "
                       "Check it in YouTube Studio.")

        if problem and update_youtube_upload(upload.id, only_if_status=["scheduled"],
                                             status="failed", error_message=problem):
            log_event(None, "youtube_publish", "failed", f"{upload.title} — {problem}")


# --- Dashboard actions ---

def reschedule(upload_id, publish_at):
    """Set a new publish time (UTC). Also how a failed or cancelled upload is retried."""
    upload = get_youtube_upload(upload_id)
    if upload.video_id:
        youtube.set_schedule(upload.video_id, publish_at)
        update_youtube_upload(upload_id, publish_at=publish_at, status="scheduled",
                              error_message=None)
        return

    fields = {"publish_at": publish_at, "status": "queued", "error_message": None}
    if publish_at != upload.publish_at:
        # The old time is baked into the session; finishing it could publish at that time.
        fields.update(session_url=None, bytes_sent=0)
    update_youtube_upload(upload_id, **fields)


def cancel(upload_id):
    """Stop the video from being published. If it is on YouTube it stays there, private."""
    if update_youtube_upload(upload_id, only_if_status=["queued", "uploading"],
                             status="cancelled", error_message=None):
        # If the last chunk was already in flight, the worker removes the schedule itself.
        return
    upload = get_youtube_upload(upload_id)
    if upload.status == "scheduled":
        youtube.set_schedule(upload.video_id, None)
        update_youtube_upload(upload_id, status="cancelled", error_message=None)


def remove(upload_id, delete_from_youtube=False):
    """Drop a finished, failed or cancelled upload from the list, with its local files."""
    upload = get_youtube_upload(upload_id)
    if delete_from_youtube and upload.video_id:
        youtube.delete_video(upload.video_id)
    _remove_files(upload)
    delete_youtube_upload(upload_id)


# --- Thread ---

def _run_loop():
    last_check = 0
    while True:
        try:
            _upload_next()

            due = any(u.publish_at <= datetime.utcnow() for u in get_youtube_uploads(["scheduled"]))
            if time.time() - last_check > (DUE_CHECK_SECONDS if due else ROUTINE_CHECK_SECONDS):
                last_check = time.time()
                check_published()
        except Exception as e:
            print(f"YouTube upload worker: {type(e).__name__}: {e}")
        time.sleep(POLL_SECONDS)


def start_upload_worker():
    """Start the worker once per server process. Safe to call on every Streamlit rerun."""
    global _started
    with _lock:
        if _started:
            return
        _started = True
        threading.Thread(target=_run_loop, daemon=True).start()
