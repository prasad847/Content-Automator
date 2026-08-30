"""One-off migration: add the LinkedIn token columns to `connections`.

models.init_db() uses create_all, which only ever creates missing tables - it never
alters an existing one - so a `connections` table created before LinkedIn support needs
these three columns added by hand. Every statement is IF NOT EXISTS, so running this
more than once is harmless.

    python migrate_connections.py
"""

from sqlalchemy import text

from models import engine

STATEMENTS = [
    "ALTER TABLE connections ADD COLUMN IF NOT EXISTS refresh_token TEXT",
    "ALTER TABLE connections ADD COLUMN IF NOT EXISTS expires_at TIMESTAMP",
    "ALTER TABLE connections ADD COLUMN IF NOT EXISTS account_name VARCHAR",
]


def migrate():
    with engine.begin() as conn:
        # create_all first, so a database that has never had a connections table at all
        # gets one here rather than failing on the ALTERs.
        from models import Base
        Base.metadata.create_all(conn)

        for statement in STATEMENTS:
            conn.execute(text(statement))
            print(f"  ok: {statement}")

    print("connections table is up to date.")


if __name__ == "__main__":
    migrate()
