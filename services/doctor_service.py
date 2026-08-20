"""Specialties, doctors, weekly availability slots.

create_doctor() is the ONLY function anywhere in this codebase that can
create a doctor login. It is called exclusively from views/admin_portal.py,
which only renders inside an authenticated admin session (see views/auth_view.py
routing). Patients and doctors have no UI path and no service function that
reaches this code.
"""
import datetime as dt

from core.database import session_scope
from core.security import hash_password
from models.models import Doctor, DoctorSlot, ROLE_DOCTOR, Specialty, User

DAY_NAMES = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def schedule_summary(doctor_id) -> str:
    """Formats a doctor's weekly slots like the mentor's UI:
    'Morning · Mon, Wed, Fri · 09:00-13:00'. Returns '' if no slots set."""
    slots = get_weekly_slots(doctor_id)
    if not slots:
        return ""
    days_seen = []
    for s in slots:
        if s["day"][:3] not in days_seen:
            days_seen.append(s["day"][:3])
    start = min(s["start"] for s in slots)
    end = max(s["end"] for s in slots)
    period = "Morning" if start < "12:00" else "Evening"
    return f"{period} · {', '.join(days_seen)} · {start}-{end}"


def display_name(doctor_like) -> str:
    name = doctor_like.get("name") or doctor_like.get("full_name") or ""
    return name if name.lower().startswith("dr") else f"Dr. {name}"


# ---------------------------------------------------------------- specialties
def list_specialties():
    with session_scope() as s:
        rows = s.query(Specialty).order_by(Specialty.name).all()
        return [
            {"id": r.id, "name": r.name, "description": r.description, "icon": r.icon}
            for r in rows
        ]


def add_specialty(name, description, icon):
    with session_scope() as s:
        if s.query(Specialty).filter(Specialty.name == name).first():
            return False, "That specialty already exists."
        s.add(Specialty(name=name, description=description, icon=icon or "\U0001FA7A"))
    return True, "Specialty added."


# -------------------------------------------------------------------- doctors
def create_doctor(full_name, email, temp_password, specialty_id, experience_years,
                   consultation_fee, bio="", qualification="", registration_no=""):
    """Admin-only. Creates the login (User, role=doctor) and the Doctor profile
    in a single transaction."""
    email = email.strip().lower()
    with session_scope() as s:
        if s.query(User).filter(User.email == email).first():
            return False, "A user with this email already exists."

        user = User(
            full_name=full_name.strip(),
            email=email,
            password_hash=hash_password(temp_password),
            role=ROLE_DOCTOR,
            is_active=True,
        )
        s.add(user)
        s.flush()  # obtain user.id before creating the Doctor row

        doctor = Doctor(
            user_id=user.id,
            specialty_id=specialty_id,
            bio=bio,
            experience_years=experience_years,
            consultation_fee=consultation_fee,
            qualification=qualification,
            registration_no=registration_no,
        )
        s.add(doctor)

    return True, "Doctor account created successfully."


def list_doctors(specialty_id=None, search=None, sort="fee_asc"):
    with session_scope() as s:
        q = s.query(Doctor).join(User).join(Specialty, isouter=True)
        if specialty_id:
            q = q.filter(Doctor.specialty_id == specialty_id)
        if search:
            q = q.filter(User.full_name.ilike(f"%{search}%"))
        rows = q.all()

        result = [
            {
                "doctor_id": d.id,
                "user_id": d.user_id,
                "name": d.user.full_name,
                "specialty": d.specialty.name if d.specialty else "General",
                "specialty_icon": d.specialty.icon if d.specialty else "\U0001FA7A",
                "experience_years": d.experience_years,
                "fee": float(d.consultation_fee or 0),
                "bio": d.bio,
                "qualification": d.qualification or "",
                "registration_no": d.registration_no or "",
            }
            for d in rows
        ]

    if sort == "fee_asc":
        result.sort(key=lambda x: x["fee"])
    elif sort == "fee_desc":
        result.sort(key=lambda x: -x["fee"])
    elif sort == "experience":
        result.sort(key=lambda x: -x["experience_years"])
    return result


def get_doctor_by_user(user_id):
    with session_scope() as s:
        d = s.query(Doctor).filter(Doctor.user_id == user_id).first()
        if not d:
            return None
        return {
            "doctor_id": d.id,
            "name": d.user.full_name,
            "specialty": d.specialty.name if d.specialty else "General",
            "experience_years": d.experience_years,
            "fee": float(d.consultation_fee or 0),
            "qualification": d.qualification or "",
            "registration_no": d.registration_no or "",
        }


def get_weekly_slots(doctor_id):
    with session_scope() as s:
        rows = (
            s.query(DoctorSlot)
            .filter(DoctorSlot.doctor_id == doctor_id, DoctorSlot.is_active == True)  # noqa: E712
            .order_by(DoctorSlot.day_of_week, DoctorSlot.start_time)
            .all()
        )
        return [
            {
                "day": DAY_NAMES[r.day_of_week],
                "day_of_week": r.day_of_week,
                "start": r.start_time.strftime("%H:%M"),
                "end": r.end_time.strftime("%H:%M"),
            }
            for r in rows
        ]


def set_weekly_schedule(doctor_id, days, day_start, day_end, slot_minutes):
    """Replaces the doctor's slots on the given weekdays with a fresh set of
    back-to-back slots of length `slot_minutes` between day_start and day_end."""
    with session_scope() as s:
        day_indices = [DAY_NAMES.index(d) for d in days]
        s.query(DoctorSlot).filter(
            DoctorSlot.doctor_id == doctor_id,
            DoctorSlot.day_of_week.in_(day_indices),
        ).delete(synchronize_session=False)

        cur = dt.datetime.combine(dt.date.today(), day_start)
        end = dt.datetime.combine(dt.date.today(), day_end)
        step = dt.timedelta(minutes=slot_minutes)

        new_slots = []
        while cur + step <= end:
            for day_idx in day_indices:
                new_slots.append(
                    DoctorSlot(
                        doctor_id=doctor_id,
                        day_of_week=day_idx,
                        start_time=cur.time(),
                        end_time=(cur + step).time(),
                        is_active=True,
                    )
                )
            cur += step
        s.add_all(new_slots)

    return True, "Weekly schedule saved."
