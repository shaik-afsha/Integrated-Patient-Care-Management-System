"""Run ONCE if you already have an existing PCMS-HS database, to pick up
new indexes added in a performance-audit pass (see MILESTONE4_NOTES.md's
"Phase 10 — Database" section):

    python migrate_add_indexes.py

Why this is needed: SQLAlchemy's `Base.metadata.create_all()` (called by
seed_data.py / migrate_milestone3.py's init_db()) only creates tables that
don't exist yet — it never adds an index to a column on a table that
already exists. `users.role`, `appointments.status`, and
`appointments.scheduled_date` are all filtered on constantly (every
dashboard load, the chatbot's appointment/analytics tools) but aren't
foreign keys, so — unlike `appointments.patient_id`/`doctor_id`, which
MySQL/InnoDB indexes automatically as part of enforcing the FK constraint
— they were never indexed at all until now.

Safe to run more than once: it checks each index by name first and skips
anything already present, and it never drops or rewrites any existing
data — this only adds indexes, nothing else.

If you're setting up a brand-new database instead (nothing to migrate),
you don't need this at all — a fresh `python seed_data.py` already creates
the tables with these indexes from the current models/models.py.
"""
from sqlalchemy import inspect, text

from core.database import engine

# table -> [(index_name, column_name), ...]
NEW_INDEXES = {
    "users": [("ix_users_role", "role")],
    "appointments": [
        ("ix_appointments_status", "status"),
        ("ix_appointments_scheduled_date", "scheduled_date"),
    ],
}


def main():
    inspector = inspect(engine)
    with engine.begin() as conn:
        for table, indexes in NEW_INDEXES.items():
            if not inspector.has_table(table):
                print(f"  (skip) table '{table}' doesn't exist yet — nothing to migrate.")
                continue
            existing = {ix["name"] for ix in inspector.get_indexes(table)}
            for index_name, column in indexes:
                if index_name in existing:
                    print(f"  ok      {table}.{column} already indexed ({index_name})")
                    continue
                print(f"  adding  index {index_name} on {table}.{column}")
                conn.execute(text(f"CREATE INDEX {index_name} ON {table} ({column})"))

    print("\nDone. You can now run:  streamlit run app.py")


if __name__ == "__main__":
    main()
