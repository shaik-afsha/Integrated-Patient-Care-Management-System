"""Quick smoke test for the services/database layer — no Streamlit, no LLM,
just confirms the app can actually reach MySQL and the core services return
sane data. Useful right after `python seed_data.py` to sanity-check the setup
before firing up `streamlit run app.py`.

Run with:  python testing_main.py
"""
from core.config import settings
from core.database import session_scope
from models.models import User
from services import doctor_service, pharmacy_service


def check_db_connection():
    with session_scope() as s:
        count = s.query(User).count()
    print(f"  ok   database reachable ({settings.db_name}) — {count} user(s)")


def check_specialties():
    rows = doctor_service.list_specialties()
    print(f"  ok   {len(rows)} specialty(ies) seeded" if rows else "  warn  no specialties — did you run seed_data.py?")


def check_doctors():
    rows = doctor_service.list_doctors()
    print(f"  ok   {len(rows)} doctor(s) seeded" if rows else "  warn  no doctors yet")


def check_pharmacy():
    rows = pharmacy_service.list_medicines()
    with_photo = sum(1 for m in rows if m["has_photo"])
    print(f"  ok   {len(rows)} medicine(s) seeded, {with_photo} with a real photo"
          if rows else "  warn  no medicines yet")


def check_llm_configured():
    if settings.llm_configured:
        print(f"  ok   GROQ_API_KEY is set (model={settings.groq_model})")
    else:
        print("  warn  GROQ_API_KEY not set — SmartCare AI will show a friendly warning instead of chatting")


def main():
    print("PCMS-HS smoke test\n")
    for check in (check_db_connection, check_specialties, check_doctors, check_pharmacy, check_llm_configured):
        try:
            check()
        except Exception as exc:  # noqa: BLE001
            print(f"  FAIL  {check.__name__}: {exc}")
    print("\nDone.")


if __name__ == "__main__":
    main()
