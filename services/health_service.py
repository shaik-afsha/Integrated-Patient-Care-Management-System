"""Vitals: recording, latest snapshot, and trend history."""
import datetime as dt

from core.database import session_scope
from models.models import HealthRecord

# For each metric: (label, attribute, unit, "lower"|"higher" is-better direction)
METRICS = [
    ("Heart rate", "heart_rate", "bpm", "lower"),
    ("Ejection fraction", "ejection_fraction", "%", "higher"),
    ("SpO2", "pulse_oximetry", "%", "higher"),
    ("Troponin", "troponin", "ng/mL", "lower"),
    ("Cardiac output", "cardiac_output", "L/min", "higher"),
]


def add_record(patient_id, doctor_id, blood_pressure, heart_rate, spo2,
               ejection_fraction, cardiac_output, troponin, diagnosis, ecg_note):
    with session_scope() as s:
        rec = HealthRecord(
            patient_id=patient_id,
            doctor_id=doctor_id,
            blood_pressure=blood_pressure,
            heart_rate=heart_rate,
            pulse_oximetry=spo2,
            ejection_fraction=ejection_fraction,
            cardiac_output=cardiac_output,
            troponin=troponin,
            diagnosis=diagnosis,
            ecg_note=ecg_note,
        )
        s.add(rec)
    return True, "Health record saved."


def _to_dict(r: HealthRecord) -> dict:
    return {
        "recorded_at": r.recorded_at.isoformat() if r.recorded_at else None,
        "blood_pressure": r.blood_pressure,
        "heart_rate": r.heart_rate,
        "pulse_oximetry": r.pulse_oximetry,
        "ejection_fraction": r.ejection_fraction,
        "cardiac_output": float(r.cardiac_output) if r.cardiac_output is not None else None,
        "troponin": float(r.troponin) if r.troponin is not None else None,
        "diagnosis": r.diagnosis,
        "ecg_note": r.ecg_note,
    }


def latest_vitals(patient_id):
    with session_scope() as s:
        r = (
            s.query(HealthRecord)
            .filter(HealthRecord.patient_id == patient_id)
            .order_by(HealthRecord.recorded_at.desc())
            .first()
        )
        return _to_dict(r) if r else None


def history(patient_id, limit=20):
    with session_scope() as s:
        rows = (
            s.query(HealthRecord)
            .filter(HealthRecord.patient_id == patient_id)
            .order_by(HealthRecord.recorded_at.desc())
            .limit(limit)
            .all()
        )
        return [_to_dict(r) for r in reversed(rows)]  # oldest -> newest for charting


def trend_report(patient_id) -> str:
    """Python computes every delta — never left to the LLM to eyeball."""
    records = history(patient_id, limit=20)
    if len(records) < 2:
        return "Not enough recorded vitals yet to compute a trend."

    first, last = records[0], records[-1]
    lines = [
        f"Vitals trend across {len(records)} records, "
        f"{first['recorded_at'][:10]} -> {last['recorded_at'][:10]}:"
    ]
    for label, attr, unit, better in METRICS:
        a, b = first.get(attr), last.get(attr)
        if a is None or b is None:
            continue
        delta = round(b - a, 2)
        if delta == 0:
            verdict = "unchanged"
        elif (delta < 0 and better == "lower") or (delta > 0 and better == "higher"):
            verdict = "improving"
        else:
            verdict = "worsening"
        arrow = "down" if delta < 0 else "up"
        lines.append(f"- {label}: {a} -> {b} {unit}, {arrow} {abs(delta)} ({verdict})")
    return "\n".join(lines)
