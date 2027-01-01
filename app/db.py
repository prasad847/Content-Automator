import json
from datetime import datetime, timedelta
from sqlalchemy import and_, or_
from sqlalchemy.orm import sessionmaker
from models import engine, Job, Transcript, ContentItem, Connection, Log, YouTubeUpload

Session = sessionmaker(bind=engine)


def create_job(drive_file_id, file_name, instructions=None):
    """Return the existing job for this Drive file if one exists, otherwise create a new one."""
    session = Session()

    existing_job = session.query(Job).filter(Job.drive_file_id == drive_file_id).first()
    if existing_job:
        session.close()
        return existing_job

    job = Job(drive_file_id=drive_file_id, file_name=file_name, status="uploaded", instructions=instructions)
    session.add(job)
    session.commit()
    session.refresh(job)
    session.close()
    return job


def save_transcript(job_id, text):
    """Save a transcript linked to a job, and update the job's status."""
    session = Session()

    transcript = Transcript(job_id=job_id, text=text)
    session.add(transcript)

    job = session.query(Job).filter(Job.id == job_id).first()
    job.status = "transcribed"

    session.commit()
    session.close()


def save_content_items(job_id, content_type, items_list):
    """Save each item in the list as its own row, numbered 1, 2, 3..."""
    session = Session()
    for index, item_dict in enumerate(items_list, start=1):
        item = ContentItem(
            job_id=job_id,
            content_type=content_type,
            item_index=index,
            content=json.dumps(item_dict),
            status="draft"
        )
        session.add(item)
    session.commit()
    session.close()


def update_job_status(job_id, status):
    """Update a job's overall pipeline status."""
    session = Session()
    job = session.query(Job).filter(Job.id == job_id).first()
    job.status = status
    session.commit()
    session.close()


def get_all_jobs():
    """Return all jobs, most recent first."""
    session = Session()
    jobs = session.query(Job).order_by(Job.id.desc()).all()
    session.close()
    return jobs


def get_job(job_id):
    """Return a single job by ID."""
    session = Session()
    job = session.query(Job).filter(Job.id == job_id).first()
    session.close()
    return job


def get_transcript_text(job_id):
    """Return the transcript text for a job, or None if not found."""
    session = Session()
    transcript = session.query(Transcript).filter(Transcript.job_id == job_id).first()
    session.close()
    return transcript.text if transcript else None


def get_content_items(job_id):
    """Return only the CURRENT version of each content item for a job."""
    session = Session()
    items = (
        session.query(ContentItem)
        .filter(ContentItem.job_id == job_id)
        .filter(ContentItem.is_final == True)
        .order_by(ContentItem.content_type, ContentItem.item_index)
        .all()
    )
    session.close()
    return items


def update_content_item_status(item_id, status):
    """Approve a content item, or delete it entirely if rejected."""
    session = Session()
    item = session.query(ContentItem).filter(ContentItem.id == item_id).first()

    if status == "rejected":
        session.delete(item)
    else:
        item.status = status

    session.commit()
    session.close()


def update_content_item_text(item_id, new_content_dict):
    """Save edited content for an item."""
    session = Session()
    item = session.query(ContentItem).filter(ContentItem.id == item_id).first()
    item.content = json.dumps(new_content_dict)
    session.commit()
    session.close()


def update_content_item_schedule(item_id, scheduled_datetime):
    """Save a publish date/time for a content item."""
    session = Session()
    item = session.query(ContentItem).filter(ContentItem.id == item_id).first()
    item.scheduled_at = scheduled_datetime
    session.commit()
    session.close()


def get_dated_content_items():
    """Return content items that were scheduled or published, for the calendar."""
    session = Session()
    items = (
        session.query(ContentItem)
        .filter(or_(ContentItem.scheduled_at.isnot(None), ContentItem.published_at.isnot(None)))
        .all()
    )
    session.close()
    return items


def regenerate_content_item(old_item_id, new_content_dict):
    """Replace a content item with a new version, deleting the old one entirely."""
    session = Session()

    old_item = session.query(ContentItem).filter(ContentItem.id == old_item_id).first()
    job_id = old_item.job_id
    content_type = old_item.content_type
    item_index = old_item.item_index
    next_version = old_item.version + 1

    session.delete(old_item)

    new_item = ContentItem(
        job_id=job_id,
        content_type=content_type,
        item_index=item_index,
        content=json.dumps(new_content_dict),
        version=next_version,
        status="draft",
        is_final=True
    )
    session.add(new_item)
    session.commit()
    session.close()


def reset_and_regenerate_item(old_item_id, new_content_dict):
    """Fully discard a post - its text, hook, image, and all generation state - and replace
    it with a brand new draft, exactly as if it had just been generated for the first time.
    The old row is deleted; the new row starts at version 1, stage 'post', with every
    hook/image/final field back at its column default."""
    session = Session()

    old_item = session.query(ContentItem).filter(ContentItem.id == old_item_id).first()
    job_id = old_item.job_id
    content_type = old_item.content_type
    item_index = old_item.item_index

    session.delete(old_item)

    new_item = ContentItem(
        job_id=job_id,
        content_type=content_type,
        item_index=item_index,
        content=json.dumps(new_content_dict),
        version=1,
        status="draft",
        is_final=True,
        stage="post",
    )
    session.add(new_item)
    session.commit()
    session.close()


def get_approved_items(job_id):
    """Return all approved content items for a job, current versions only."""
    session = Session()
    items = (
        session.query(ContentItem)
        .filter(ContentItem.job_id == job_id)
        .filter(ContentItem.is_final == True)
        .filter(ContentItem.status == "approved")
        .order_by(ContentItem.content_type, ContentItem.item_index)
        .all()
    )
    session.close()
    return items


def get_analytics_summary():
    """Return overall counts across the whole pipeline."""
    session = Session()

    total_jobs = session.query(Job).count()

    total_content_items = session.query(ContentItem).filter(ContentItem.is_final == True).count()
    approved_items = session.query(ContentItem).filter(ContentItem.is_final == True, ContentItem.status == "approved").count()
    rejected_items = session.query(ContentItem).filter(ContentItem.is_final == True, ContentItem.status == "rejected").count()
    draft_items = session.query(ContentItem).filter(ContentItem.is_final == True, ContentItem.status == "draft").count()
    scheduled_items = session.query(ContentItem).filter(
        ContentItem.is_final == True,
        ContentItem.status == "approved",
        ContentItem.scheduled_at.isnot(None)
    ).count()

    type_counts = {}
    all_current_items = session.query(ContentItem).filter(ContentItem.is_final == True).all()
    for item in all_current_items:
        type_counts[item.content_type] = type_counts.get(item.content_type, 0) + 1

    session.close()

    return {
        "total_jobs": total_jobs,
        "total_content_items": total_content_items,
        "approved_items": approved_items,
        "rejected_items": rejected_items,
        "draft_items": draft_items,
        "scheduled_items": scheduled_items,
        "type_counts": type_counts,
    }


def log_event(job_id, stage, status, message=None):
    """Record a pipeline event (success or failure) permanently."""
    session = Session()
    log = Log(job_id=job_id, stage=stage, status=status, message=message)
    session.add(log)
    session.commit()
    session.close()


def get_logs(job_id=None):
    """Return logs, optionally filtered to one job, most recent first."""
    session = Session()
    query = session.query(Log)
    if job_id is not None:
        query = query.filter(Log.job_id == job_id)
    logs = query.order_by(Log.created_at.desc()).all()
    session.close()
    return logs


# --- Video pipeline (reel_idea, youtube_idea) ---------------------------------
# script -> video -> caption -> hook -> image (thumbnail) -> complete. The hook and
# image stages reuse the text-platform helpers below, since a thumbnail is just an
# image with the hook composited onto it.

def save_script_format(item_id, script_format):
    """Record which length variant (short/long/full) the script was written for."""
    session = Session()
    item = session.query(ContentItem).filter(ContentItem.id == item_id).first()
    item.script_format = script_format
    session.commit()
    session.close()


def approve_script_and_advance(item_id):
    """Approve the script and move the item into the caption stage.

    This used to advance to a "video" stage where the user uploaded the video they had
    shot. That stage is out of scope for this version - see the commented-out block
    below - so the script now leads straight into the caption.
    """
    session = Session()
    item = session.query(ContentItem).filter(ContentItem.id == item_id).first()
    item.status = "approved"
    item.stage = "caption"
    session.commit()
    session.close()


# --- Video upload: out of scope for this version -----------------------------
# Reels and YouTube are scoped to drafting only (script, caption, hook, thumbnail),
# with no publishing, so there is nothing for an uploaded video file to feed into.
# The video_path / video_status columns are left on the model and in the database so
# that restoring this is just a matter of uncommenting - no migration needed.
#
# def save_video(item_id, video_path):
#     """Attach an uploaded video file. Resets the caption and any final approval, because
#     a different take can change what the caption should say."""
#     session = Session()
#     item = session.query(ContentItem).filter(ContentItem.id == item_id).first()
#     item.video_path = video_path
#     item.video_status = "draft"
#     item.final_status = "draft"
#     session.commit()
#     session.close()
#
#
# def approve_video_and_advance(item_id):
#     """Approve the uploaded video and move the item into the caption stage."""
#     session = Session()
#     item = session.query(ContentItem).filter(ContentItem.id == item_id).first()
#     item.video_status = "approved"
#     item.stage = "caption"
#     session.commit()
#     session.close()


def save_caption(item_id, caption_text):
    """Save a freshly generated/regenerated caption in draft status, bumping its version
    and clearing any final approval since the published text would change."""
    session = Session()
    item = session.query(ContentItem).filter(ContentItem.id == item_id).first()
    item.caption_content = caption_text
    item.caption_status = "draft"
    item.caption_version = (item.caption_version or 0) + 1
    item.final_status = "draft"
    session.commit()
    session.close()


def approve_caption_and_advance(item_id):
    """Approve the caption and move the item into the hook stage, where the thumbnail
    text is written before the thumbnail image itself is generated."""
    session = Session()
    item = session.query(ContentItem).filter(ContentItem.id == item_id).first()
    item.caption_status = "approved"
    item.stage = "hook"
    session.commit()
    session.close()


def reset_video_item_to_script(item_id):
    """Send an item back to the script stage, discarding the video, caption, hook and
    thumbnail. Used when the user wants to reshoot against a different script."""
    session = Session()
    item = session.query(ContentItem).filter(ContentItem.id == item_id).first()
    item.stage = "script"
    item.status = "draft"
    item.video_path = None
    item.video_status = "draft"
    item.caption_content = None
    item.caption_status = "draft"
    item.caption_version = 0
    item.hook_content = None
    item.hook_status = "draft"
    item.hook_version = 0
    item.image_path = None
    item.image_status = "draft"
    item.image_version = 0
    item.hook_on_image = False
    item.final_image_path = None
    item.final_status = "draft"
    item.scheduled_at = None
    item.error_message = None
    session.commit()
    session.close()


# --- Text platform pipeline ---------------------------------------------------

def approve_post_and_advance(item_id):
    """Approve the post text stage and move the item into the hook stage."""
    session = Session()
    item = session.query(ContentItem).filter(ContentItem.id == item_id).first()
    item.status = "approved"
    item.stage = "hook"
    session.commit()
    session.close()


def save_hook(item_id, hook_text):
    """Save a freshly generated/regenerated hook, in draft status. Bumps hook_version and
    invalidates any existing hook+image composition and final approval, since the hook changed."""
    session = Session()
    item = session.query(ContentItem).filter(ContentItem.id == item_id).first()
    item.hook_content = hook_text
    item.hook_status = "draft"
    item.hook_version = (item.hook_version or 0) + 1
    item.hook_on_image = False
    item.final_image_path = None
    item.final_status = "draft"
    session.commit()
    session.close()


def skip_hook_and_advance(item_id):
    """Move past the hook stage without one, into the image stage.

    Recorded as "skipped" rather than "approved" so the publish step can tell the
    difference between a hook the user rejected and one that simply hasn't been written
    yet, and so the stage tracker can show it as passed over rather than completed.
    """
    session = Session()
    item = session.query(ContentItem).filter(ContentItem.id == item_id).first()
    item.hook_content = None
    item.hook_status = "skipped"
    item.hook_version = 0
    # Without a hook there is nothing to composite onto the image.
    item.hook_on_image = False
    item.final_image_path = None
    item.stage = "image"
    session.commit()
    session.close()


def skip_image_and_complete(item_id):
    """Move past the image stage without one, straight to complete. The post will
    publish as text only, since there is no image to attach."""
    session = Session()
    item = session.query(ContentItem).filter(ContentItem.id == item_id).first()
    item.image_path = None
    item.image_status = "skipped"
    item.image_version = 0
    item.hook_on_image = False
    item.final_image_path = None
    item.stage = "complete"
    session.commit()
    session.close()


def revisit_stage(item_id, stage):
    """Send a completed item back to its hook or image stage.

    Skipping is meant to be a shortcut, not a one-way door: without this the only way
    to add a hook or image after skipping would be a full reset that discards the post.
    """
    if stage not in ("hook", "image"):
        raise ValueError(f"Cannot revisit stage: {stage}")

    session = Session()
    item = session.query(ContentItem).filter(ContentItem.id == item_id).first()
    item.stage = stage
    if stage == "hook":
        item.hook_status = "draft"
    else:
        item.image_status = "draft"
    item.final_status = "draft"
    session.commit()
    session.close()


def approve_hook_and_advance(item_id):
    """Approve the hook and move the item into the image stage."""
    session = Session()
    item = session.query(ContentItem).filter(ContentItem.id == item_id).first()
    item.hook_status = "approved"
    item.stage = "image"
    session.commit()
    session.close()


def save_image(item_id, image_path):
    """Save a freshly generated/regenerated image's file path, in draft status. Bumps
    image_version and invalidates any existing hook+image composition and final approval,
    since the base image changed."""
    session = Session()
    item = session.query(ContentItem).filter(ContentItem.id == item_id).first()
    item.image_path = image_path
    item.image_status = "draft"
    item.image_version = (item.image_version or 0) + 1
    item.hook_on_image = False
    item.final_image_path = None
    item.final_status = "draft"
    session.commit()
    session.close()


def approve_image_and_complete(item_id):
    """Approve the image and mark the item's pipeline as complete."""
    session = Session()
    item = session.query(ContentItem).filter(ContentItem.id == item_id).first()
    item.image_status = "approved"
    item.stage = "complete"
    session.commit()
    session.close()


def save_final_composition(item_id, final_image_path, hook_on_image):
    """Save (or clear) the hook-on-image composited result. Clears any prior final approval,
    since the final visual changed."""
    session = Session()
    item = session.query(ContentItem).filter(ContentItem.id == item_id).first()
    item.final_image_path = final_image_path
    item.hook_on_image = hook_on_image
    item.final_status = "draft"
    session.commit()
    session.close()


def approve_final(item_id):
    """Mark the final hook+image+post combination as approved, ready to publish."""
    session = Session()
    item = session.query(ContentItem).filter(ContentItem.id == item_id).first()
    item.final_status = "final_approved"
    item.error_message = None
    session.commit()
    session.close()


def approve_and_schedule(item_id, scheduled_datetime):
    """Approve the final version and schedule it to auto-publish at the given date/time.
    The background scheduler (services.scheduler_service) picks this up once it's due."""
    session = Session()
    item = session.query(ContentItem).filter(ContentItem.id == item_id).first()
    item.final_status = "scheduled"
    item.scheduled_at = scheduled_datetime
    item.error_message = None
    session.commit()
    session.close()


def cancel_schedule(item_id):
    """Revert a scheduled item back to approved-but-not-scheduled, clearing its publish time."""
    session = Session()
    item = session.query(ContentItem).filter(ContentItem.id == item_id).first()
    item.final_status = "final_approved"
    item.scheduled_at = None
    session.commit()
    session.close()


def _change_schedule(item_id, from_statuses, fields):
    # Conditional, because the calendar may be showing a post that has since gone out.
    session = Session()
    changed = (
        session.query(ContentItem)
        .filter(ContentItem.id == item_id)
        .filter(ContentItem.status != "published")
        .filter(ContentItem.final_status.in_(from_statuses))
        .update(fields, synchronize_session=False)
    )
    session.commit()
    session.close()
    return bool(changed)


def reschedule_content_item(item_id, scheduled_datetime):
    """Move a scheduled post, or retry a failed one, at a new time. Returns False if the
    post is no longer in a state where that makes sense."""
    return _change_schedule(item_id, ["scheduled", "failed"], {
        "final_status": "scheduled", "scheduled_at": scheduled_datetime, "error_message": None,
    })


def cancel_scheduled_item(item_id):
    """cancel_schedule, but only if the post is still waiting to go out."""
    return _change_schedule(item_id, ["scheduled"],
                            {"final_status": "final_approved", "scheduled_at": None})


def get_due_scheduled_items():
    """Return content items whose scheduled publish time has arrived, for the background publisher."""
    session = Session()
    items = (
        session.query(ContentItem)
        .filter(ContentItem.final_status == "scheduled")
        .filter(ContentItem.scheduled_at.isnot(None))
        .filter(ContentItem.scheduled_at <= datetime.now())
        .all()
    )
    session.close()
    return items


def mark_content_item_failed(item_id, error_message):
    """Record a publish failure without losing the approved content."""
    session = Session()
    item = session.query(ContentItem).filter(ContentItem.id == item_id).first()
    item.final_status = "failed"
    item.error_message = error_message
    session.commit()
    session.close()


def update_publish_flags(item_id, include_text, include_hook, include_image):
    """Save which combination of text/hook/image should actually be published."""
    session = Session()
    item = session.query(ContentItem).filter(ContentItem.id == item_id).first()
    item.publish_include_text = include_text
    item.publish_include_hook = include_hook
    item.publish_include_image = include_image
    session.commit()
    session.close()


def mark_content_item_published(item_id):
    """Mark a content item as published, recording when it happened."""
    session = Session()
    item = session.query(ContentItem).filter(ContentItem.id == item_id).first()
    item.status = "published"
    item.final_status = "published"
    item.published_at = datetime.utcnow()
    session.commit()
    session.close()


def get_connection(platform):
    """Return the saved connection for a platform (e.g. 'facebook'), or None if not connected."""
    session = Session()
    connection = session.query(Connection).filter(Connection.platform == platform).first()
    session.close()
    return connection


def save_connection(platform, page_id, access_token, refresh_token=None,
                    expires_in=None, account_name=None):
    """Create or update the saved connection for a platform.

    expires_in is the seconds-from-now lifetime OAuth providers return; it's stored as
    an absolute timestamp so a later check doesn't need to know when the token arrived.
    Facebook passes neither expiry field (its Page tokens don't expire), so both stay
    NULL there and connection_status() reports such a connection as simply connected.
    """
    session = Session()
    connection = session.query(Connection).filter(Connection.platform == platform).first()

    expires_at = datetime.utcnow() + timedelta(seconds=int(expires_in)) if expires_in else None

    if connection:
        connection.page_id = page_id
        connection.access_token = access_token
        # Only overwrite the optional fields when the caller supplied them, so a
        # re-auth that returns no refresh token doesn't wipe a working one.
        if refresh_token is not None:
            connection.refresh_token = refresh_token
        if expires_at is not None:
            connection.expires_at = expires_at
        if account_name is not None:
            connection.account_name = account_name
    else:
        connection = Connection(
            platform=platform,
            page_id=page_id,
            access_token=access_token,
            refresh_token=refresh_token,
            expires_at=expires_at,
            account_name=account_name,
        )
        session.add(connection)

    session.commit()
    session.close()


def delete_connection(platform):
    """Forget a platform's saved token, so the user can reconnect from scratch."""
    session = Session()
    session.query(Connection).filter(Connection.platform == platform).delete()
    session.commit()
    session.close()


def connection_status(platform):
    """Summarise a connection for the Connections page.

    Returns a dict with connected / expired / account_name / page_id / expires_at.
    A connection with no expires_at is treated as non-expiring, which is correct for
    Facebook Page tokens derived from a long-lived user token.
    """
    connection = get_connection(platform)
    if not connection:
        return {"connected": False, "expired": False, "account_name": None,
                "page_id": None, "expires_at": None}

    expired = bool(connection.expires_at and connection.expires_at <= datetime.utcnow())
    return {
        "connected": True,
        "expired": expired,
        "account_name": connection.account_name,
        "page_id": connection.page_id,
        "expires_at": connection.expires_at,
    }


# --- YouTube scheduled uploads --------------------------------------------------
# The upload worker and the dashboard both write these rows, so status changes are
# conditional UPDATEs: each side only moves a row out of the state it expects.

def create_youtube_upload(**fields):
    """Queue a video for the upload worker. Returns the new row's id."""
    session = Session()
    upload = YouTubeUpload(status="queued", bytes_sent=0, **fields)
    session.add(upload)
    session.commit()
    upload_id = upload.id
    session.close()
    return upload_id


def get_youtube_upload(upload_id):
    session = Session()
    upload = session.query(YouTubeUpload).filter(YouTubeUpload.id == upload_id).first()
    session.close()
    return upload


def get_youtube_uploads(statuses=None):
    """Return YouTube uploads, optionally only those in the given statuses, soonest first."""
    session = Session()
    query = session.query(YouTubeUpload)
    if statuses:
        query = query.filter(YouTubeUpload.status.in_(statuses))
    uploads = query.order_by(YouTubeUpload.publish_at.asc()).all()
    session.close()
    return uploads


def update_youtube_upload(upload_id, only_if_status=None, only_if_worker=None, **fields):
    """Update a row, optionally only while it is still in one of the given statuses and
    owned by the given worker. Returns whether the row was changed."""
    session = Session()
    query = session.query(YouTubeUpload).filter(YouTubeUpload.id == upload_id)
    if only_if_status:
        query = query.filter(YouTubeUpload.status.in_(only_if_status))
    if only_if_worker:
        query = query.filter(YouTubeUpload.worker_id == only_if_worker)
    changed = query.update(fields, synchronize_session=False)
    session.commit()
    session.close()
    return bool(changed)


def claim_next_youtube_upload(worker_id, stale_after_seconds):
    """Take ownership of the most urgent queued upload, or of one whose worker died
    part-way (its heartbeat stopped). Returns the row, or None if there is no work."""
    now = datetime.utcnow()
    claimable = or_(
        YouTubeUpload.status == "queued",
        and_(YouTubeUpload.status == "uploading",
             YouTubeUpload.heartbeat_at < now - timedelta(seconds=stale_after_seconds)),
    )
    session = Session()
    try:
        candidate = (session.query(YouTubeUpload.id).filter(claimable)
                     .order_by(YouTubeUpload.publish_at.asc()).first())
        if not candidate:
            return None
        # Re-checking the condition in the UPDATE is what stops two workers claiming one row.
        claimed = (session.query(YouTubeUpload)
                   .filter(YouTubeUpload.id == candidate[0]).filter(claimable)
                   .update({"status": "uploading", "worker_id": worker_id,
                            "heartbeat_at": now, "error_message": None},
                           synchronize_session=False))
        session.commit()
    finally:
        session.close()
    return get_youtube_upload(candidate[0]) if claimed else None


def delete_youtube_upload(upload_id):
    """Forget an upload. Does not touch the video on YouTube."""
    session = Session()
    session.query(YouTubeUpload).filter(YouTubeUpload.id == upload_id).delete()
    session.commit()
    session.close()
