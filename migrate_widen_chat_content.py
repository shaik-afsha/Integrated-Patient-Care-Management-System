"""Run ONCE if you already have an existing PCMS-HS database and are
hitting this error when uploading a medicine/report photo in the chatbot:

    sqlalchemy.exc.DataError: (pymysql.err.DataError) (1406, "Data too
    long for column 'content' at row 1")

    python migrate_widen_chat_content.py

Why this happens: `chat_messages.content` was a plain TEXT column, which
MySQL caps at 65,535 bytes (~64KB). The OCR result card (see
services/ocr_service.py's to_medicine_cards) embeds the uploaded photo
directly in the message as a base64 data: URI so it keeps showing after a
reload — and a single downsized JPEG thumbnail's base64 form alone
routinely exceeds that 64KB ceiling, which MySQL rejects outright instead
of silently truncating.

Why this script is needed at all: `Base.metadata.create_all()` (called by
seed_data.py / migrate_milestone3.py's init_db()) only creates tables that
don't exist yet — it never alters an existing column's type. A brand-new
database created after this fix already gets LONGTEXT automatically from
models/models.py; this script is only for a database that already existed
before this fix landed.

Safe to run more than once — it checks the column's current type first
and skips the ALTER if it's already LONGTEXT. Widening a column's max size
never touches or risks existing data (MySQL doesn't need to rewrite
existing rows to allow a larger future value).
"""
from sqlalchemy import inspect, text

from core.database import engine


def main():
    inspector = inspect(engine)
    if not inspector.has_table("chat_messages"):
        print("  (skip) table 'chat_messages' doesn't exist yet — nothing to migrate.")
        return

    columns = {c["name"]: c for c in inspector.get_columns("chat_messages")}
    current_type = str(columns.get("content", {}).get("type", "")).upper()
    if "LONGTEXT" in current_type:
        print("  ok      chat_messages.content is already LONGTEXT")
        return

    print(f"  widening chat_messages.content from {current_type or 'TEXT'} to LONGTEXT")
    with engine.begin() as conn:
        conn.execute(text("ALTER TABLE chat_messages MODIFY COLUMN content LONGTEXT"))

    print("\nDone. You can now run:  streamlit run app.py")


if __name__ == "__main__":
    main()
