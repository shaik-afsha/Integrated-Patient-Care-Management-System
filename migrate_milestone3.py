"""Run ONCE after pulling in the Milestone 3 files, if you already have an
existing database from Milestone 1/2:

    python migrate_milestone3.py

Why this is needed: SQLAlchemy's `Base.metadata.create_all()` (called by
seed_data.py) only creates tables that don't exist yet — it never alters an
existing table to add new columns. Milestone 3 adds new columns to
`medicines`, `prescriptions` and `prescription_items`, plus a brand-new
`medical_reports` table. This script:

  1. Creates any missing tables (medical_reports) — safe, additive only.
  2. Inspects the existing tables and ALTERs in only the columns that are
     genuinely missing — it never drops or rewrites anything, and it's safe
     to run more than once (already-present columns are skipped).
  3. Seeds the 12-medicine catalog and loads the real product photos from
     assets/med_images/ — same as seed_data.py does, and just as safe to
     re-run: add_medicine() skips any name that already exists, and
     set_photo() only ever overwrites that one medicine's photo.

If you'd rather start fresh instead, you can just drop the database and
re-run `python seed_data.py` — but that loses any real data you'd added.
"""
from sqlalchemy import inspect, text

from core.database import engine, init_db

# table -> [(column_name, DDL type), ...]
NEW_COLUMNS = {
    "medicines": [
        ("strength", "VARCHAR(40)"),
        ("form", "VARCHAR(20) DEFAULT 'tablet'"),
        ("photo_data", "LONGBLOB"),
        ("photo_mime", "VARCHAR(50)"),
    ],
    "prescriptions": [
        ("advice", "TEXT"),
        ("valid_until", "DATE"),
    ],
    "prescription_items": [
        ("qty", "INT DEFAULT 0"),
    ],
    "doctors": [
        ("qualification", "VARCHAR(120)"),
        ("registration_no", "VARCHAR(60)"),
    ],
}


def main():
    print("Creating any new tables (e.g. medical_reports) ...")
    init_db()

    inspector = inspect(engine)
    with engine.begin() as conn:
        for table, columns in NEW_COLUMNS.items():
            if not inspector.has_table(table):
                print(f"  (skip) table '{table}' doesn't exist yet — nothing to migrate.")
                continue
            existing = {c["name"] for c in inspector.get_columns(table)}
            for col_name, ddl_type in columns:
                if col_name in existing:
                    print(f"  ok      {table}.{col_name} already present")
                    continue
                print(f"  adding  {table}.{col_name} {ddl_type}")
                conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {col_name} {ddl_type}"))

    # Columns must exist BEFORE this runs, since seeding writes strength/form/
    # photo_data — importing here (not at module load time) guarantees the
    # ALTERs above have already happened first.
    print("\nSeeding the medicine catalog + real product photos ...")
    import seed_data
    seed_data.seed_specialties()
    seed_data.seed_medicines()
    seed_data.seed_med_images()

    print("\nMigration complete. You can now run:  streamlit run app.py")


if __name__ == "__main__":
    main()
