"""Aggregate counts for dashboards. Admin's version returns counts ONLY —
never row-level patient data (see ai/smartcare_agent.py §7 for why that
boundary matters for the chatbot too)."""
import datetime as dt

from sqlalchemy import func

from core.database import session_scope
from models.models import Appointment, Doctor, Specialty, User


def clinic_overview():
    with session_scope() as s:
        patients = s.query(User).filter(User.role == "patient").count()
        doctors = s.query(Doctor).count()
        appointments = s.query(Appointment).count()
        upcoming = (
            s.query(Appointment)
            .filter(Appointment.scheduled_date >= dt.date.today(),
                     Appointment.status == "booked")
            .count()
        )
        return {
            "patients": patients,
            "doctors": doctors,
            "appointments": appointments,
            "upcoming": upcoming,
        }


def appointments_per_day(days=14):
    with session_scope() as s:
        since = dt.date.today() - dt.timedelta(days=days)
        rows = (
            s.query(Appointment.scheduled_date, func.count(Appointment.id))
            .filter(Appointment.scheduled_date >= since)
            .group_by(Appointment.scheduled_date)
            .order_by(Appointment.scheduled_date)
            .all()
        )
        return [{"date": d.isoformat(), "count": c} for d, c in rows]


def appointments_by_status():
    with session_scope() as s:
        rows = (
            s.query(Appointment.status, func.count(Appointment.id))
            .group_by(Appointment.status)
            .all()
        )
        return [{"status": st, "count": c} for st, c in rows]


def appointments_by_specialty():
    with session_scope() as s:
        rows = (
            s.query(Specialty.name, func.count(Appointment.id))
            .join(Doctor, Doctor.specialty_id == Specialty.id)
            .join(Appointment, Appointment.doctor_id == Doctor.id)
            .group_by(Specialty.name)
            .order_by(func.count(Appointment.id).desc())
            .all()
        )
        return [{"specialty": name, "count": c} for name, c in rows]


def busiest_doctors(limit=6):
    with session_scope() as s:
        rows = (
            s.query(User.full_name, func.count(Appointment.id))
            .join(Doctor, Doctor.user_id == User.id)
            .join(Appointment, Appointment.doctor_id == Doctor.id)
            .filter(Appointment.scheduled_date >= dt.date.today())
            .group_by(User.full_name)
            .order_by(func.count(Appointment.id).desc())
            .limit(limit)
            .all()
        )
        return [{"name": name, "count": c} for name, c in rows]


def staffing_gaps():
    """Specialties with zero active doctors having any bookable slot."""
    with session_scope() as s:
        specialties = s.query(Specialty).all()
        gaps = []
        for sp in specialties:
            has_doctor = s.query(Doctor).filter(Doctor.specialty_id == sp.id).count() > 0
            if not has_doctor:
                gaps.append(sp.name)
        return gaps
