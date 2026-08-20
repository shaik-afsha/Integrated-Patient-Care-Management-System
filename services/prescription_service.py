"""E-prescriptions: doctor writes them, patients/admin can view them."""
import datetime as dt

from core.database import session_scope
from models.models import Doctor, Medicine, Prescription, PrescriptionItem, User

DEFAULT_VALID_DAYS = 30


def _item_dict(s, i: PrescriptionItem) -> dict:
    med = s.query(Medicine).get(i.medicine_id)
    return {
        "medicine_id": i.medicine_id,
        "medicine": med.name if med else "?",
        "form": med.form if med else "",
        "dosage": i.dosage,
        "frequency": i.frequency,
        "duration": i.duration,
        "qty": i.qty or 0,
        "instructions": i.instructions,
    }


def _age_from_dob(dob):
    if not dob:
        return None
    today = dt.date.today()
    return today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day))


def _latest_vitals_brief(patient_id):
    """A tiny BP/Pulse snapshot for the prescription letterhead — reuses
    health_service so there's one source of truth for "latest vitals", not a
    second copy of that query. Weight isn't tracked anywhere in this system
    (HealthRecord has no weight column), so it's always omitted rather than
    faked — the report layout simply doesn't show a field we have no real
    data for."""
    from services import health_service
    v = health_service.latest_vitals(patient_id)
    if not v:
        return {"bp": "", "pulse": ""}
    return {
        "bp": v.get("blood_pressure") or "",
        "pulse": f"{v['heart_rate']} bpm" if v.get("heart_rate") is not None else "",
    }


def get_full(prescription_id):
    """One prescription with everything needed to render a PDF: patient/doctor
    names, specialty, diagnosis, advice, validity, itemized medicines, and a
    light vitals snapshot for the letterhead."""
    with session_scope() as s:
        rx = s.query(Prescription).get(prescription_id)
        if not rx:
            return None
        doctor = s.query(Doctor).get(rx.doctor_id)
        patient = s.query(User).get(rx.patient_id)
        items = [_item_dict(s, i) for i in rx.items]
        age = _age_from_dob(patient.dob) if patient else None
        vitals = _latest_vitals_brief(rx.patient_id)
        return {
            "id": rx.id,
            "rx_code": rx.rx_code,
            "date": rx.created_at.date().isoformat(),
            "valid_until": rx.valid_until.isoformat() if rx.valid_until else "",
            "doctor_name": doctor.user.full_name if doctor and doctor.user else "",
            "specialty": doctor.specialty.name if doctor and doctor.specialty else "",
            "doctor_qualification": doctor.qualification if doctor else "",
            "doctor_registration_no": doctor.registration_no if doctor else "",
            "patient_name": patient.full_name if patient else "",
            "patient_gender": patient.gender if patient else "",
            "patient_phone": patient.phone if patient else "",
            "patient_age": age,
            "vitals_bp": vitals["bp"],
            "vitals_pulse": vitals["pulse"],
            "diagnosis": rx.diagnosis or "",
            "advice": rx.advice or "",
            "status": rx.status,
            "items": items,
        }


def patient_snapshot(patient_id):
    """Age/gender/phone + a light vitals snapshot for one patient — used by
    the doctor's live preview (prescribe_view.py) so it shows the same
    fields the final PDF will, before the prescription is even saved."""
    with session_scope() as s:
        patient = s.query(User).get(patient_id)
        if not patient:
            return {"gender": "", "phone": "", "age": None, "bp": "", "pulse": ""}
        gender, phone = patient.gender or "", patient.phone or ""
        age = _age_from_dob(patient.dob)
    vitals = _latest_vitals_brief(patient_id)
    return {"gender": gender, "phone": phone, "age": age, "bp": vitals["bp"], "pulse": vitals["pulse"]}


def _next_rx_code(session) -> str:
    count = session.query(Prescription).count() + 1
    return f"RX-{count:05d}"


def create_prescription(doctor_id, patient_id, diagnosis, items, advice="",
                         valid_days=DEFAULT_VALID_DAYS, deduct_stock=True):
    """items: list of dicts with medicine_id, dosage, frequency, duration,
    qty, instructions. Deducts dispensed quantity from pharmacy stock (never
    below zero) so the catalog stays consistent with what's actually issued."""
    if not items:
        return False, "Add at least one medication."

    with session_scope() as s:
        rx = Prescription(
            rx_code=_next_rx_code(s),
            patient_id=patient_id,
            doctor_id=doctor_id,
            diagnosis=diagnosis,
            advice=advice,
            valid_until=dt.date.today() + dt.timedelta(days=valid_days),
            status="active",
        )
        s.add(rx)
        s.flush()

        for it in items:
            s.add(PrescriptionItem(
                prescription_id=rx.id,
                medicine_id=it["medicine_id"],
                dosage=it.get("dosage", ""),
                frequency=it.get("frequency", ""),
                duration=it.get("duration", ""),
                qty=int(it.get("qty") or 0),
                instructions=it.get("instructions", ""),
            ))
            if deduct_stock:
                med = s.query(Medicine).get(it["medicine_id"])
                if med:
                    med.stock_qty = max(0, (med.stock_qty or 0) - int(it.get("qty") or 0))
    return True, "Prescription created."


def update_status(prescription_id, status):
    with session_scope() as s:
        rx = s.query(Prescription).get(prescription_id)
        if not rx:
            return False, "Prescription not found."
        rx.status = status
    return True, "Prescription status updated."


def list_all(status=None):
    """Flattened rows: one row per medicine line, for the admin table."""
    with session_scope() as s:
        q = s.query(Prescription)
        if status and status != "All":
            q = q.filter(Prescription.status == status)
        rows = []
        for rx in q.order_by(Prescription.created_at.desc()).all():
            doctor = s.query(Doctor).get(rx.doctor_id)
            patient = s.query(User).get(rx.patient_id)
            for item in rx.items:
                med = s.query(Medicine).get(item.medicine_id)
                rows.append({
                    "rx_code": rx.rx_code,
                    "date": rx.created_at.date().isoformat(),
                    "doctor": doctor.user.full_name if doctor else "?",
                    "patient": patient.full_name if patient else "?",
                    "medicine": med.name if med else "?",
                    "dosage": item.dosage,
                    "frequency": item.frequency,
                    "duration": item.duration,
                    "qty": item.qty or 0,
                    "diagnosis": rx.diagnosis,
                    "status": rx.status,
                })
        return rows


def list_for_doctor(doctor_id):
    with session_scope() as s:
        rx_rows = (
            s.query(Prescription)
            .filter(Prescription.doctor_id == doctor_id)
            .order_by(Prescription.created_at.desc())
            .all()
        )
        out = []
        for rx in rx_rows:
            patient = s.query(User).get(rx.patient_id)
            meds = ", ".join(
                (s.query(Medicine).get(i.medicine_id).name if s.query(Medicine).get(i.medicine_id) else "?")
                for i in rx.items
            )
            out.append({
                "id": rx.id,
                "rx_code": rx.rx_code,
                "date": rx.created_at.date().isoformat(),
                "patient": patient.full_name if patient else "?",
                "medicines": meds,
                "diagnosis": rx.diagnosis,
                "status": rx.status,
            })
        return out


def list_for_patient(patient_id):
    with session_scope() as s:
        rx_rows = (
            s.query(Prescription)
            .filter(Prescription.patient_id == patient_id)
            .order_by(Prescription.created_at.desc())
            .all()
        )
        out = []
        for rx in rx_rows:
            doctor = s.query(Doctor).get(rx.doctor_id)
            items = [_item_dict(s, i) for i in rx.items]
            out.append({
                "id": rx.id,
                "rx_code": rx.rx_code,
                "date": rx.created_at.date().isoformat(),
                "valid_until": rx.valid_until.isoformat() if rx.valid_until else "",
                "doctor": doctor.user.full_name if doctor else "?",
                "specialty": doctor.specialty.name if doctor and doctor.specialty else "",
                "diagnosis": rx.diagnosis,
                "advice": rx.advice or "",
                "status": rx.status,
                "items": items,
            })
        return out
