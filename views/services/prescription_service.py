"""E-prescriptions: doctor writes them, patients/admin can view them."""
from core.database import session_scope
from models.models import Doctor, Medicine, Prescription, PrescriptionItem, User


def get_full(prescription_id):
    """One prescription with everything needed to render a PDF: patient/doctor
    names, specialty, diagnosis, and itemized medicines."""
    with session_scope() as s:
        rx = s.query(Prescription).get(prescription_id)
        if not rx:
            return None
        doctor = s.query(Doctor).get(rx.doctor_id)
        patient = s.query(User).get(rx.patient_id)
        items = [
            {
                "medicine": (s.query(Medicine).get(i.medicine_id).name
                             if s.query(Medicine).get(i.medicine_id) else "?"),
                "dosage": i.dosage,
                "frequency": i.frequency,
                "duration": i.duration,
                "instructions": i.instructions,
            }
            for i in rx.items
        ]
        return {
            "id": rx.id,
            "rx_code": rx.rx_code,
            "date": rx.created_at.date().isoformat(),
            "doctor_name": doctor.user.full_name if doctor and doctor.user else "",
            "specialty": doctor.specialty.name if doctor and doctor.specialty else "",
            "patient_name": patient.full_name if patient else "",
            "patient_gender": patient.gender if patient else "",
            "patient_phone": patient.phone if patient else "",
            "diagnosis": rx.diagnosis or "",
            "status": rx.status,
            "items": items,
        }


def _next_rx_code(session) -> str:
    count = session.query(Prescription).count() + 1
    return f"RX-{count:05d}"


def create_prescription(doctor_id, patient_id, diagnosis, items):
    """items: list of dicts with medicine_id, dosage, frequency, duration, instructions."""
    if not items:
        return False, "Add at least one medication."

    with session_scope() as s:
        rx = Prescription(
            rx_code=_next_rx_code(s),
            patient_id=patient_id,
            doctor_id=doctor_id,
            diagnosis=diagnosis,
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
                instructions=it.get("instructions", ""),
            ))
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
            items = [
                {
                    "medicine": (s.query(Medicine).get(i.medicine_id).name
                                 if s.query(Medicine).get(i.medicine_id) else "?"),
                    "dosage": i.dosage,
                    "frequency": i.frequency,
                    "duration": i.duration,
                    "instructions": i.instructions,
                }
                for i in rx.items
            ]
            out.append({
                "id": rx.id,
                "rx_code": rx.rx_code,
                "date": rx.created_at.date().isoformat(),
                "doctor": doctor.user.full_name if doctor else "?",
                "diagnosis": rx.diagnosis,
                "status": rx.status,
                "items": items,
            })
        return out
