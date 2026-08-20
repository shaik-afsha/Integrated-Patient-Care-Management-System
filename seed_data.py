"""Run once to create all tables and seed baseline data:
    python seed_data.py

Safe to re-run — it checks for existing rows before inserting.

Flags:
    --med-images   Only (re)load photos from assets/med_images/ onto the
                   existing catalog — skips everything else. Useful after
                   adding/replacing a photo file without wanting to touch
                   any other seeded data.
"""
import sys
from pathlib import Path

import datetime as dt

from core.config import settings
from core.database import init_db, session_scope
from core.security import hash_password
from models.models import ROLE_ADMIN, Specialty, User
from services import (
    appointment_service, auth_service, doctor_service, health_service,
    pharmacy_service, prescription_service,
)

MED_IMAGES_DIR = Path(__file__).resolve().parent / "assets" / "med_images"

SPECIALTIES = [
    ("Cardiology", "Heart and blood vessels", "\U0001FAC0"),
    ("Dermatology", "Skin, hair and nails", "\U0001FA79"),
    ("Emergency Medicine", "Urgent and acute care", "\U0001F691"),
    ("ENT (Ear, Nose & Throat)", "Ear, nose, throat and sinus care", "\U0001F442"),
    ("Gastroenterology", "Digestive system, liver and gut", "\U0001F4D8"),
    ("General Medicine", "Broad adult care", "\U00002795"),
    ("General Surgery", "Routine and emergency surgical care", "\U0001F52A"),
    ("Neurology", "Brain and nervous system", "\U0001F9E0"),
    ("Plastic & Cosmetic Surgery", "Reconstructive and aesthetic procedures", "\U00002728"),
    ("Pulmonology", "Lungs and breathing", "\U0001FEC1"),
]

# name, category, description, price, stock_qty, strength, form
MEDICINES = [
    ("Amlodipine 5 mg", "Cardiovascular", "Hypertension", 30, 90, "5 mg", "tablet"),
    ("Amoxicillin 500 mg", "Antibiotic", "Bacterial infection", 60, 70, "500 mg", "capsule"),
    ("Atorvastatin 20 mg", "Cardiovascular", "High cholesterol", 120, 50, "20 mg", "tablet"),
    ("Clopidogrel 75 mg", "Cardiovascular", "Post-stent prevention", 90, 40, "75 mg", "tablet"),
    ("Cough Syrup 100 ml", "Respiratory", "Dry cough relief", 70, 40, "100 ml", "syrup"),
    ("Hydrocortisone 1%", "Dermatology", "Skin inflammation", 55, 18, "1%", "cream"),
    ("Insulin Glargine 100 IU/ml", "Diabetes", "Blood-sugar control", 350, 25, "100 IU/ml", "injection"),
    ("Latanoprost 0.005%", "Ophthalmology", "Eye pressure", 210, 60, "0.005%", "drops"),
    ("Levothyroxine 50 mcg", "Endocrine", "Hypothyroidism", 80, 80, "50 mcg", "tablet"),
    ("Metformin 500 mg", "Diabetes", "Type 2 diabetes", 45, 80, "500 mg", "tablet"),
    ("Paracetamol 500 mg", "Analgesic", "Pain and fever", 15, 200, "500 mg", "tablet"),
    ("Sertraline 50 mg", "Mental Health", "Depression / anxiety", 110, 35, "50 mg", "tablet"),
]

# name, email, specialty, experience_years, fee, bio
DEMO_DOCTORS = [
    ("Anjali Deshmukh", "anjali.deshmukh@pcms-hs.local", "General Medicine", 5, 300,
     "General physician handling everyday adult health concerns."),
    ("Karthik Subramanian", "karthik.subramanian@pcms-hs.local", "Emergency Medicine", 6, 400,
     "Emergency physician covering acute injury and urgent presentations."),
    ("Neha Gupta", "neha.gupta@pcms-hs.local", "Dermatology", 4, 400,
     "Dermatologist treating acne, eczema and common skin conditions."),
    ("Ramesh Bhat", "ramesh.bhat@pcms-hs.local", "Pulmonology", 7, 500,
     "Pulmonologist managing asthma, COPD and chest infections."),
    ("Aditya Chatterjee", "aditya.chatterjee@pcms-hs.local", "Gastroenterology", 9, 600,
     "Gastroenterologist focused on digestive and liver health."),
]

# name, email, gender, phone
DEMO_PATIENTS = [
    ("Priya Raman", "priya.raman@example.com", "Female", "9876500001"),
    ("Ajay Kumar", "ajay.kumar@example.com", "Male", "9876500002"),
    ("Sunita Rao", "sunita.rao@example.com", "Female", "9876500003"),
]
DEMO_PASSWORD = "Patient@123"


def seed_admin():
    with session_scope() as s:
        existing = s.query(User).filter(User.email == settings.admin_email).first()
        if existing:
            print(f"Admin already exists: {settings.admin_email}")
            return
        s.add(User(
            full_name=settings.admin_name,
            email=settings.admin_email,
            password_hash=hash_password(settings.admin_password),
            role=ROLE_ADMIN,
            is_active=True,
        ))
    print(f"Bootstrap admin created: {settings.admin_email} / {settings.admin_password}")
    print("IMPORTANT: log in and change this password, or edit it via .env before first run.")


def seed_specialties():
    with session_scope() as s:
        existing = {sp.name for sp in s.query(Specialty).all()}
    for name, desc, icon in SPECIALTIES:
        if name not in existing:
            doctor_service.add_specialty(name, desc, icon)
    print(f"Specialties ready ({len(SPECIALTIES)}).")


def seed_medicines():
    existing = {m["name"] for m in pharmacy_service.list_medicines()}
    for name, category, desc, price, qty, strength, form in MEDICINES:
        if name not in existing:
            pharmacy_service.add_medicine(name, category, desc, price, qty, strength=strength, form=form)
    print(f"Medicine catalog ready ({len(MEDICINES)}).")


def seed_demo_doctors():
    specialties = {s["name"]: s["id"] for s in doctor_service.list_specialties()}
    existing_emails = set()
    with session_scope() as s:
        existing_emails = {u.email for u in s.query(User).all()}

    created = 0
    for name, email, specialty_name, years, fee, bio in DEMO_DOCTORS:
        if email in existing_emails:
            continue
        specialty_id = specialties.get(specialty_name)
        ok, msg = doctor_service.create_doctor(
            name, email, "Doctor@123", specialty_id, years, fee, bio,
        )
        if ok:
            created += 1
    print(f"Demo doctors ready ({created} newly created).")


def seed_demo_doctor_schedules():
    """Give each demo doctor a Mon/Wed/Fri 09:00-13:00 weekly schedule, 30-min slots."""
    docs = doctor_service.list_doctors()
    for d in docs:
        slots = doctor_service.get_weekly_slots(d["doctor_id"])
        if slots:
            continue  # already scheduled
        doctor_service.set_weekly_schedule(
            d["doctor_id"], ["Monday", "Wednesday", "Friday"],
            dt.time(9, 0), dt.time(13, 0), 30,
        )
    print("Demo doctor weekly schedules ready.")


def seed_demo_patients():
    created = 0
    for name, email, gender, phone in DEMO_PATIENTS:
        ok, _ = auth_service.register_user(name, email, gender, phone, DEMO_PASSWORD)
        if ok:
            created += 1
    print(f"Demo patients ready ({created} newly created, password: {DEMO_PASSWORD}).")


def _user_id_by_email(email):
    with session_scope() as s:
        u = s.query(User).filter(User.email == email).first()
        return u.id if u else None


def seed_demo_appointments_and_records():
    """Book a few real appointments (using actual free slots) plus sample
    vitals and one prescription, so the dashboards aren't empty."""
    docs = doctor_service.list_doctors()
    if not docs:
        return
    patient_ids = [_user_id_by_email(e) for _, e, _, _ in DEMO_PATIENTS]
    patient_ids = [p for p in patient_ids if p]
    if not patient_ids:
        return

    existing = appointment_service.list_all()
    if existing:
        print("Demo appointments already exist — skipping.")
        return

    today = dt.date.today()
    booked = 0
    for i, patient_id in enumerate(patient_ids):
        doc = docs[i % len(docs)]
        # find the next date within 14 days that has a free slot
        for offset in range(1, 14):
            on_date = today + dt.timedelta(days=offset)
            slots = appointment_service.get_available_slots(doc["doctor_id"], on_date)
            if slots:
                ok, _ = appointment_service.book_appointment(
                    patient_id, doc["doctor_id"], on_date, slots[0],
                    reason="Routine check-up", source="web",
                )
                if ok:
                    booked += 1
                break

    # Sample vitals for the first demo patient
    health_service.add_record(
        patient_ids[0], docs[0]["doctor_id"], "130/85", 86, 99, 58, 5.8, 0.03,
        "Hypertension with tachycardia", "Sinus tachycardia",
    )
    health_service.add_record(
        patient_ids[0], docs[0]["doctor_id"], "124/80", 78, 99, 60, 6.0, 0.02,
        "Hypertension, improving", "Normal sinus rhythm",
    )

    # Sample prescription for the first demo patient
    meds = pharmacy_service.list_medicines()
    amlodipine = next((m for m in meds if "Amlodipine" in m["name"]), None)
    if amlodipine:
        prescription_service.create_prescription(
            docs[0]["doctor_id"], patient_ids[0], "Hypertension with tachycardia",
            [{
                "medicine_id": amlodipine["id"], "dosage": "1 tablet",
                "frequency": "Once a day", "duration": "30 days", "instructions": "After food",
            }],
        )

    print(f"Demo appointments booked ({booked}), sample vitals + 1 prescription added.")


def seed_med_images():
    """Loads every file in assets/med_images/ onto the matching medicine by
    name (lowercase, spaces -> underscores, extension ignored) — this is
    what makes the catalog show real product photos instead of the
    placeholder illustration out of the box."""
    if not MED_IMAGES_DIR.is_dir():
        print("No assets/med_images folder found — skipping photo loading.")
        return

    by_slug = {}
    for m in pharmacy_service.list_medicines():
        slug = m["name"].lower().split(" ", 1)[0]  # first word, e.g. "amlodipine"
        by_slug.setdefault(slug, []).append(m)

    ext_mime = {
        ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
        ".webp": "image/webp", ".gif": "image/gif", ".bmp": "image/bmp",
        ".tif": "image/tiff", ".tiff": "image/tiff", ".svg": "image/svg+xml",
    }

    loaded = 0
    for file in sorted(MED_IMAGES_DIR.iterdir()):
        if file.name.lower() == "readme.md" or not file.is_file():
            continue
        slug = file.stem.lower()
        matches = by_slug.get(slug) or [
            m for name_slug, ms in by_slug.items() for m in ms if name_slug.startswith(slug)
        ]
        if not matches:
            print(f"  (skip) {file.name}: no medicine name starts with '{slug}'")
            continue
        mime = ext_mime.get(file.suffix.lower(), "image/png")
        for m in matches:
            ok, msg = pharmacy_service.set_photo(m["id"], file.read_bytes(), mime)
            if ok:
                loaded += 1
                print(f"  photo set: {m['name']} <- {file.name}")
    print(f"Medicine photos loaded ({loaded}).")


if __name__ == "__main__":
    if "--med-images" in sys.argv:
        seed_med_images()
        sys.exit(0)

    print(f"Initializing database '{settings.db_name}' ...")
    init_db()
    seed_admin()
    seed_specialties()
    seed_medicines()
    seed_med_images()
    seed_demo_doctors()
    seed_demo_doctor_schedules()
    seed_demo_patients()
    seed_demo_appointments_and_records()
    print("\nDone. Run the app with:  streamlit run app.py")
