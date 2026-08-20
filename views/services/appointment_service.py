"""Free-slot computation, booking, cancelling, listing per patient/doctor."""
import datetime as dt

from sqlalchemy.exc import IntegrityError

from core.database import session_scope
from models.models import Appointment, Doctor, DoctorSlot, User


def _fmt(a: Appointment, doctor_name=None, specialty=None, patient_name=None) -> dict:
    return {
        "id": a.id,
        "patient_id": a.patient_id,
        "doctor_id": a.doctor_id,
        "date": a.scheduled_date.isoformat(),
        "start_time": a.start_time.strftime("%H:%M"),
        "end_time": a.end_time.strftime("%H:%M") if a.end_time else None,
        "status": a.status,
        "reason": a.reason or "",
        "source": a.source,
        "doctor_name": doctor_name,
        "specialty": specialty,
        "patient_name": patient_name,
    }


def get_available_slots(doctor_id: int, on_date: dt.date):
    """Returns a sorted list of 'HH:MM' strings still free on that date."""
    with session_scope() as s:
        weekday = on_date.weekday()
        slots = (
            s.query(DoctorSlot)
            .filter(
                DoctorSlot.doctor_id == doctor_id,
                DoctorSlot.day_of_week == weekday,
                DoctorSlot.is_active == True,  # noqa: E712
            )
            .order_by(DoctorSlot.start_time)
            .all()
        )
        if not slots:
            return []

        taken = {
            a.start_time
            for a in s.query(Appointment).filter(
                Appointment.doctor_id == doctor_id,
                Appointment.scheduled_date == on_date,
                Appointment.status == "booked",
            )
        }
        return [
            sl.start_time.strftime("%H:%M") for sl in slots if sl.start_time not in taken
        ]


def book_appointment(patient_id, doctor_id, on_date: dt.date, start_time_str: str,
                      reason="", source="web"):
    """The single write path for creating an appointment. Re-validates the
    slot is still free (someone may have taken it moments ago) via the
    UniqueConstraint on (doctor_id, scheduled_date, start_time)."""
    start_time = dt.datetime.strptime(start_time_str, "%H:%M").time()

    with session_scope() as s:
        appt = Appointment(
            patient_id=patient_id,
            doctor_id=doctor_id,
            scheduled_date=on_date,
            start_time=start_time,
            status="booked",
            reason=reason,
            source=source,
        )
        s.add(appt)
        try:
            s.flush()
        except IntegrityError:
            s.rollback()
            return False, "Sorry — that slot was just taken. Please pick another."
    return True, "Appointment booked successfully."


def cancel_appointment(appointment_id, requesting_user_id=None):
    with session_scope() as s:
        appt = s.query(Appointment).get(appointment_id)
        if not appt:
            return False, "Appointment not found."
        if requesting_user_id is not None and appt.patient_id != requesting_user_id:
            return False, "You can only cancel your own appointments."
        appt.status = "cancelled"
    return True, "Appointment cancelled."


def mark_status(appointment_id, status):
    """Doctor marks an appointment as completed / no_show."""
    with session_scope() as s:
        appt = s.query(Appointment).get(appointment_id)
        if not appt:
            return False, "Appointment not found."
        appt.status = status
    return True, "Updated."


def list_for_patient(patient_id, upcoming_only=False):
    with session_scope() as s:
        q = s.query(Appointment).filter(Appointment.patient_id == patient_id)
        if upcoming_only:
            q = q.filter(Appointment.scheduled_date >= dt.date.today())
        q = q.order_by(Appointment.scheduled_date.desc(), Appointment.start_time)
        out = []
        for a in q.all():
            doc = s.query(Doctor).get(a.doctor_id)
            out.append(_fmt(
                a,
                doctor_name=doc.user.full_name if doc else "Unknown",
                specialty=doc.specialty.name if doc and doc.specialty else "",
            ))
        return out


def list_for_doctor(doctor_id, on_date=None, start_date=None, end_date=None):
    with session_scope() as s:
        q = s.query(Appointment).filter(Appointment.doctor_id == doctor_id)
        if on_date:
            q = q.filter(Appointment.scheduled_date == on_date)
        if start_date and end_date:
            q = q.filter(
                Appointment.scheduled_date >= start_date,
                Appointment.scheduled_date <= end_date,
            )
        q = q.order_by(Appointment.scheduled_date, Appointment.start_time)
        out = []
        for a in q.all():
            patient = s.query(User).get(a.patient_id)
            out.append(_fmt(a, patient_name=patient.full_name if patient else "Unknown"))
        return out


def list_all(specialty_id=None, status=None):
    """Admin view — every appointment across the clinic."""
    with session_scope() as s:
        q = s.query(Appointment).join(Doctor)
        if specialty_id:
            q = q.filter(Doctor.specialty_id == specialty_id)
        if status and status != "All":
            q = q.filter(Appointment.status == status)
        q = q.order_by(Appointment.scheduled_date.desc(), Appointment.start_time)
        out = []
        for a in q.all():
            doc = s.query(Doctor).get(a.doctor_id)
            patient = s.query(User).get(a.patient_id)
            out.append(_fmt(
                a,
                doctor_name=doc.user.full_name if doc else "Unknown",
                specialty=doc.specialty.name if doc and doc.specialty else "",
                patient_name=patient.full_name if patient else "Unknown",
            ))
        return out
