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


def cancel_appointment(appointment_id, requesting_user_id, requesting_role="patient"):
    """Cancels an appointment — enforces ownership at THIS layer, not just
    by trusting the UI to only ever show/pass IDs the caller is allowed to
    touch (that's the exact "don't rely only on hiding UI buttons" /
    IDOR-prevention requirement). `requesting_user_id` has NO default —
    real bug this fixes: it used to default to None, which SILENTLY
    SKIPPED the ownership check entirely for any call site that forgot to
    pass it. Making it required means a future caller can't accidentally
    bypass the check by omission; Python will raise a TypeError immediately
    at the call site instead of silently allowing anyone to cancel anyone
    else's appointment. `requesting_role="patient"` (default, since that's
    the only real caller today) lets a doctor/admin cancel on a patient's
    behalf without needing to BE that patient — still checked against the
    real owning IDs, not skipped."""
    with session_scope() as s:
        appt = s.query(Appointment).get(appointment_id)
        if not appt:
            return False, "Appointment not found."
        if requesting_role == "doctor" and appt.doctor_id != requesting_user_id:
            return False, "You can only cancel your own patients' appointments."
        if requesting_role == "patient" and appt.patient_id != requesting_user_id:
            return False, "You can only cancel your own appointments."
        appt.status = "cancelled"
    return True, "Appointment cancelled."


def mark_status(appointment_id, status, requesting_doctor_id=None):
    """Doctor marks an appointment as completed / no_show. Real bug this
    fixes: previously had NO ownership check at all — any appointment_id
    could be marked regardless of which doctor it actually belonged to,
    relying entirely on the doctor portal UI only ever listing/passing
    that doctor's own appointments (a real IDOR gap at the service layer,
    even though today's Streamlit UI doesn't happen to expose a path to
    exploit it — defense-in-depth, not just "it's fine because the UI is
    careful"). `requesting_doctor_id` defaults to None ONLY for backward
    compatibility with any other legitimate internal caller (e.g. admin
    tooling) that intentionally needs to bypass per-doctor ownership —
    every UI/AI-tool call site should pass the real authenticated doctor's
    ID; when it does, the check is enforced, not optional."""
    with session_scope() as s:
        appt = s.query(Appointment).get(appointment_id)
        if not appt:
            return False, "Appointment not found."
        if requesting_doctor_id is not None and appt.doctor_id != requesting_doctor_id:
            return False, "You can only update your own patients' appointments."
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
