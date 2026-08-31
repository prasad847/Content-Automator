"""One-off migration: add the video pipeline columns to `content_items`.

models.init_db() uses create_all, which only creates missing tables and never alters an
existing one, so these have to be added by hand. Every statement is IF NOT EXISTS, so
running this more than once is harmless.

    python migrate_video_pipeline.py
"""

from sqlalchemy import text

from models import engine, Base

STATEMENTS = [
    "ALTER TABLE content_items ADD COLUMN IF NOT EXISTS script_format VARCHAR",
    "ALTER TABLE content_items ADD COLUMN IF NOT EXISTS video_path TEXT",
    "ALTER TABLE content_items ADD COLUMN IF NOT EXISTS video_status VARCHAR DEFAULT 'draft'",
    "ALTER TABLE content_items ADD COLUMN IF NOT EXISTS caption_content TEXT",
    "ALTER TABLE content_items ADD COLUMN IF NOT EXISTS caption_status VARCHAR DEFAULT 'draft'",
    "ALTER TABLE content_items ADD COLUMN IF NOT EXISTS caption_version INTEGER DEFAULT 0",
]


def migrate():
    with engine.begin() as conn:
        Base.metadata.create_all(conn)

        for statement in STATEMENTS:
            conn.execute(text(statement))
            print(f"  ok: {statement}")

    print("content_items is up to date for the video pipeline.")


if __name__ == "__main__":
    migrate()
