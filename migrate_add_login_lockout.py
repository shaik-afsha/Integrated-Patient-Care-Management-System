"""Run ONCE if you already have an existing PCMS-HS database, to pick up
brute-force login protection added in a production-readiness pass (see
MILESTONE4_NOTES.md's "Security / Authentication" section):

    python migrate_add_login_lockout.py

Why this is needed: `Base.metadata.create_all()` only creates tables that
don't exist yet — it never adds a column to a table that already exists.
`users.failed_login_attempts` and `users.locked_until` are new columns on
an existing table.

Safe to run more than once: checks each column by name first and skips
anything already present. Never touches existing rows' data — new columns
get NULL/0 defaults, meaning every existing account starts with zero
failed attempts and no lockout, exactly as if they'd just been created.

If you're setting up a brand-new database instead, you don't need this —
`python seed_data.py` already creates the table with these columns from
the current models/models.py.
"""
from sqlalchemy import inspect, text

from core.database import engine


def main():
    inspector = inspect(engine)
    if not inspector.has_table("users"):
        print("  (skip) table 'users' doesn't exist yet — nothing to migrate.")
        return

    existing = {c["name"] for c in inspector.get_columns("users")}
    with engine.begin() as conn:
        if "failed_login_attempts" not in existing:
            print("  adding  users.failed_login_attempts")
            conn.execute(text(
                "ALTER TABLE users ADD COLUMN failed_login_attempts INT NOT NULL DEFAULT 0"
            ))
        else:
            print("  ok      users.failed_login_attempts already exists")

        if "locked_until" not in existing:
            print("  adding  users.locked_until")
            conn.execute(text("ALTER TABLE users ADD COLUMN locked_until DATETIME NULL"))
        else:
            print("  ok      users.locked_until already exists")

    print("\nDone. You can now run:  streamlit run app.py")


if __name__ == "__main__":
    main()
