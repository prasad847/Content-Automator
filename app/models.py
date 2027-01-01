# Manual migration for existing databases (run once in pgAdmin):
# ALTER TABLE content_items ADD COLUMN published_at TIMESTAMP;
# ALTER TABLE content_items ADD COLUMN hook_version INTEGER DEFAULT 1;
# ALTER TABLE content_items ADD COLUMN image_version INTEGER DEFAULT 1;
# ALTER TABLE content_items ADD COLUMN hook_on_image BOOLEAN DEFAULT FALSE;
# ALTER TABLE content_items ADD COLUMN final_image_path TEXT;
# ALTER TABLE content_items ADD COLUMN final_status VARCHAR DEFAULT 'draft';
# ALTER TABLE content_items ADD COLUMN error_message TEXT;
# The new `connections` table is picked up automatically the next time
# `python models.py` is run (init_db uses create_all, which only creates
# tables that don't exist yet — it never alters existing ones).
#
# LinkedIn support added these to an already-existing `connections` table, so they
# also need the manual migration (run once in pgAdmin):
# ALTER TABLE connections ADD COLUMN refresh_token TEXT;
# ALTER TABLE connections ADD COLUMN expires_at TIMESTAMP;
# ALTER TABLE connections ADD COLUMN account_name VARCHAR;

from sqlalchemy import create_engine, Column, Integer, BigInteger, String, Text, DateTime, ForeignKey, Boolean
from sqlalchemy.orm import declarative_base, relationship
from datetime import datetime
import os
from dotenv import load_dotenv

load_dotenv()

DATABASE_URL = os.getenv("DATABASE_URL")
engine = create_engine(DATABASE_URL)
Base = declarative_base()


class Job(Base):
    __tablename__ = "jobs"

    id = Column(Integer, primary_key=True)
    drive_file_id = Column(String, unique=True)
    file_name = Column(String)
    status = Column(String, default="uploaded")  # uploaded, transcribing, generating, awaiting_approval, scheduled, published, failed
    instructions = Column(Text, nullable=True)  # guidance from the instructions text box
    created_at = Column(DateTime, default=datetime.utcnow)

    transcript = relationship("Transcript", back_populates="job", uselist=False)
    content_items = relationship("ContentItem", back_populates="job")


class Transcript(Base):
    __tablename__ = "transcripts"

    id = Column(Integer, primary_key=True)
    job_id = Column(Integer, ForeignKey("jobs.id"))
    text = Column(Text)
    provider = Column(String, default="groq-whisper-large-v3-turbo")
    created_at = Column(DateTime, default=datetime.utcnow)

    job = relationship("Job", back_populates="transcript")


class ContentItem(Base):
    __tablename__ = "content_items"

    id = Column(Integer, primary_key=True)
    job_id = Column(Integer, ForeignKey("jobs.id"))
    content_type = Column(String)  # facebook_post, x_post, news_article, reel_idea, youtube_idea
    item_index = Column(Integer, default=1)  # which post number in the batch (1-5)
    content = Column(Text)  # JSON for this ONE item only
    version = Column(Integer, default=1)
    status = Column(String, default="draft")  # draft, approved, rejected, published
    scheduled_at = Column(DateTime, nullable=True)  # when this post should be published
    published_at = Column(DateTime, nullable=True)  # when this post was actually published
    is_final = Column(Boolean, default=True)  # True = current version, False = superseded history

    stage = Column(String, default="post")  # post, hook, image, complete
    hook_content = Column(Text, nullable=True)
    hook_status = Column(String, default="draft")  # draft, approved
    hook_version = Column(Integer, default=0)  # bumps each time a hook is (re)generated
    image_path = Column(Text, nullable=True)
    image_status = Column(String, default="draft")  # draft, approved
    image_version = Column(Integer, default=0)  # bumps each time an image is (re)generated
    hook_on_image = Column(Boolean, default=False)  # whether the hook text is composited onto the image
    final_image_path = Column(Text, nullable=True)  # image with hook text burned in, when hook_on_image is True
    final_status = Column(String, default="draft")  # draft, final_approved, scheduled, published, failed
    error_message = Column(Text, nullable=True)  # last publish error, if any
    publish_include_text = Column(Boolean, default=True)
    publish_include_hook = Column(Boolean, default=False)
    publish_include_image = Column(Boolean, default=False)

    # --- Video pipeline (reel_idea, youtube_idea) ---
    # These types run a longer flow than the text platforms: script -> video -> caption
    # -> hook -> thumbnail -> complete. The hook and image stages are the same columns
    # the text platforms use, because a thumbnail is just an image with the hook text
    # composited onto it - exactly what final_image_path already holds.
    script_format = Column(String, nullable=True)  # reel: short | long. youtube: full
    video_path = Column(Text, nullable=True)  # the file the user shot and uploaded
    video_status = Column(String, default="draft")  # draft, approved
    caption_content = Column(Text, nullable=True)  # the post caption, written from the script
    caption_status = Column(String, default="draft")  # draft, approved
    caption_version = Column(Integer, default=0)  # bumps each time a caption is (re)generated

    created_at = Column(DateTime, default=datetime.utcnow)

    job = relationship("Job", back_populates="content_items")


class Connection(Base):
    __tablename__ = "connections"

    id = Column(Integer, primary_key=True)
    platform = Column(String, unique=True)  # e.g. "facebook", "linkedin"
    # For Facebook this is the Page ID; for LinkedIn it's the author URN the post is
    # attributed to (urn:li:person:... or urn:li:organization:...).
    page_id = Column(String)
    access_token = Column(Text)
    # Facebook Page tokens derived from a long-lived user token never expire, so these
    # three stay NULL there. LinkedIn access tokens last ~60 days and only approved
    # apps get a refresh token, so a LinkedIn connection tracks its own expiry.
    refresh_token = Column(Text, nullable=True)
    expires_at = Column(DateTime, nullable=True)
    account_name = Column(String, nullable=True)  # display name, shown on Connections
    created_at = Column(DateTime, default=datetime.utcnow)


class YouTubeUpload(Base):
    """A ready-made video the user uploaded to be scheduled on YouTube.

    Separate from content_items because these have no source audio, script or approval
    stages - only a file, its metadata and a publish time.
    """
    __tablename__ = "youtube_uploads"

    id = Column(Integer, primary_key=True)
    file_path = Column(Text)  # local copy, deleted once the video is confirmed public
    original_name = Column(String)
    file_size = Column(BigInteger)
    thumbnail_path = Column(Text, nullable=True)
    title = Column(String(100))
    description = Column(Text, default="")
    tags = Column(Text, default="")  # comma separated
    made_for_kids = Column(Boolean, default=False)
    # Naive UTC, unlike content_items.scheduled_at (local time): this value is handed to
    # YouTube, which works in UTC.
    publish_at = Column(DateTime)
    # queued -> uploading -> scheduled -> published, or failed / cancelled
    status = Column(String, default="queued")
    bytes_sent = Column(BigInteger, default=0)
    session_url = Column(Text, nullable=True)  # resumable upload session
    channel_id = Column(String, nullable=True)  # the channel the session/video belongs to
    video_id = Column(String, nullable=True)
    error_message = Column(Text, nullable=True)
    worker_id = Column(String, nullable=True)  # which worker currently owns the upload
    heartbeat_at = Column(DateTime, nullable=True)  # a stale one means that worker died
    created_at = Column(DateTime, default=datetime.utcnow)


class Log(Base):
    __tablename__ = "logs"

    id = Column(Integer, primary_key=True)
    job_id = Column(Integer, ForeignKey("jobs.id"), nullable=True)
    stage = Column(String)  # e.g. transcription, facebook_post, linkedin_post, etc.
    status = Column(String)  # success, failed
    message = Column(Text, nullable=True)  # error details, or None on success
    created_at = Column(DateTime, default=datetime.utcnow)


def init_db():
    """Create all tables in Postgres if they don't already exist."""
    Base.metadata.create_all(engine)
    print("Tables created successfully.")


if __name__ == "__main__":
    init_db()