"""SmartCare AI — a Groq tool-calling agent. The model NEVER invents numbers:
every fact it states comes from calling one of the tools below, which run
real SQLAlchemy queries. Each tool is scoped to the caller's role so, for
example, a patient's tool set can only ever touch that one patient's rows,
and an admin's tools return aggregate counts only — never another named
patient's personal health data. This mirrors the boundary already enforced
in services/analytics_service.py.
"""
import datetime as dt
import json
import logging
import re

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.tools import tool

from core.config import settings
from services import (
    analytics_service, appointment_service, doctor_service,
    health_service, pharmacy_service, prescription_service,
)

_log = logging.getLogger("smartcare")

MAX_TOOL_ROUNDS = 8

# The exact confirmation text start_booking_flow returns. Defined once so we
# can recognize and neutralize it when it comes back as prior conversation
# history — feeding this literal sentence back to the model on the NEXT
# question was what caused it to re-trigger booking for unrelated questions
# (the model pattern-matched on its own previous reply).
BOOKING_OPENED_TEXT = (
    "I've opened the booking assistant below — pick a specialty, doctor, "
    "date and time there, then confirm."
)


# ---------------------------------------------------------------- Patient tools
def _patient_tools(user, signals):
    patient_id = user["id"]

    @tool
    def my_profile() -> str:
        """The current user's own basic account details (name, email, phone,
        gender). Use this for 'what's my profile', 'what email do you have
        on file for me', or similar account-info questions."""
        parts = [f"Name: {user.get('full_name') or '-'}", f"Email: {user.get('email') or '-'}"]
        if user.get("gender"):
            parts.append(f"Gender: {user['gender']}")
        if user.get("phone"):
            parts.append(f"Phone: {user['phone']}")
        return "\n".join(parts)

    @tool
    def my_upcoming_appointments() -> str:
        """List the current user's own upcoming (still-booked) appointments (date, doctor, specialty)."""
        rows = appointment_service.list_for_patient(patient_id, upcoming_only=True)
        if not rows:
            return "No upcoming appointments."
        return "\n".join(
            f"- {r['date']} {r['start_time']} with Dr. {r['doctor_name']} ({r['specialty']}), status={r['status']}"
            for r in rows
        )

    @tool
    def my_appointment_summary() -> str:
        """Get counts of the current user's own appointments broken down by status —
        use this for questions like 'how many appointments are completed', 'how many
        are pending/upcoming', 'how many did I cancel', or 'how many appointments do
        I have in total'. Python computes every count here — never estimate it yourself."""
        rows = appointment_service.list_for_patient(patient_id)
        if not rows:
            return "No appointments on record at all."
        counts = {}
        for r in rows:
            counts[r["status"]] = counts.get(r["status"], 0) + 1
        lines = [f"Total appointments: {len(rows)}"]
        lines += [f"- {status}: {count}" for status, count in sorted(counts.items())]
        return "\n".join(lines)

    @tool
    def my_latest_vitals() -> str:
        """Get the current user's most recently recorded vitals and diagnosis — use this
        for 'what is my health condition' / 'how am I doing health-wise' type questions.
        This returns several distinct values (blood pressure, heart rate, SpO2,
        ejection fraction, cardiac output, troponin, diagnosis) — present them to
        the user as a short bulleted list, one value per line, never as one
        run-on sentence."""
        v = health_service.latest_vitals(patient_id)
        if not v:
            return "No vitals recorded yet."
        return json.dumps(v)

    @tool
    def my_vitals_trend() -> str:
        """Get a computed trend (improving/worsening) across the current user's recorded vitals history. Python computes every number — never estimate this yourself."""
        return health_service.trend_report(patient_id)

    @tool
    def my_prescriptions() -> str:
        """List the current user's own prescriptions and medications."""
        rows = prescription_service.list_for_patient(patient_id)
        if not rows:
            return "No prescriptions on file."
        out = []
        for r in rows:
            meds = "; ".join(f"{i['medicine']} ({i['dosage']}, {i['frequency']})" for i in r["items"])
            out.append(f"- {r['rx_code']} · {r['date']} · Dr. {r['doctor']} · {r['diagnosis']} · {meds} · status={r['status']}")
        return "\n".join(out)

    @tool
    def find_doctors(specialty: str = "") -> str:
        """Find doctors, optionally filtered by specialty name (e.g. 'Cardiology'). Returns name, specialty, fee, experience. Use this for general 'list the doctors' style questions — for 'which doctor charges the most' use top_fee_doctors instead."""
        specialty_id = None
        if specialty and specialty.strip():
            specialties = doctor_service.list_specialties()
            specialty_id = next(
                (s["id"] for s in specialties if specialty.strip().lower() in s["name"].lower()),
                None,
            )
        docs = doctor_service.list_doctors(specialty_id=specialty_id)
        if not docs:
            return "No doctors found."
        return "\n".join(
            f"- Dr. {d['name']} — {d['specialty']}, ₹{d['fee']:.0f}, {d['experience_years']}y experience"
            for d in docs[:15]
        )

    @tool
    def top_fee_doctors(n: int = 3) -> str:
        """List the N doctors with the HIGHEST consultation fee, highest first (default 3).
        Use this for questions like 'which doctor charges the most', 'top 3 most expensive
        doctors', or 'highest fee doctors'. Python sorts these — never guess the ranking yourself."""
        docs = doctor_service.list_doctors(sort="fee_desc")
        if not docs:
            return "No doctors found."
        top = docs[:max(1, n)]
        return "\n".join(
            f"{i+1}. Dr. {d['name']} — {d['specialty']}, ₹{d['fee']:.0f}"
            for i, d in enumerate(top)
        )

    @tool
    def check_doctor_availability(doctor_name: str, date: str) -> str:
        """Check a specific doctor's free time slots on a given date (YYYY-MM-DD). doctor_name is a partial match on their name."""
        docs = doctor_service.list_doctors(search=doctor_name)
        if not docs:
            return f"No doctor found matching '{doctor_name}'."
        doc = docs[0]
        try:
            on_date = dt.date.fromisoformat(date)
        except ValueError:
            return "Date must be in YYYY-MM-DD format."
        slots = appointment_service.get_available_slots(doc["doctor_id"], on_date)
        if not slots:
            return f"Dr. {doc['name']} has no free slots on {date}."
        return f"Dr. {doc['name']} free slots on {date}: " + ", ".join(slots)

    @tool
    def start_booking_flow() -> str:
        """Open the guided booking assistant. ONLY call this when the CURRENT message
        explicitly asks to book, schedule, arrange, reschedule, or make a NEW appointment
        (e.g. 'book an appointment', 'I want to see a doctor', 'schedule me with
        Dr. X'). Do NOT call this for questions about existing appointments, health,
        prescriptions, or doctor listings — even if you called this tool earlier in the
        conversation. Do NOT try to book it yourself with a date/time you infer; the
        guided assistant shows only real, currently-free slots and the patient confirms
        explicitly before anything is written to the database."""
        signals["start_booking"] = True
        return BOOKING_OPENED_TEXT

    @tool
    def medicine_lookup(name: str = "") -> str:
        """Look up medicines in the pharmacy catalog by (partial) name — returns
        category, what it's used for, price and stock. Use this for 'what is
        X used for' / 'tell me about medicine X' style questions."""
        meds = pharmacy_service.list_medicines()
        matches = [m for m in meds if name.lower() in m["name"].lower()] if name else meds
        if not matches:
            return "No matching medicines."
        return "\n".join(
            f"- {m['name']} ({m['category']}) — used for: {m['description'] or 'not specified'} "
            f"— ₹{m['price']:.0f}, stock {m['stock_qty']}"
            for m in matches[:15]
        )

    @tool
    def find_medicine_for_condition(condition: str) -> str:
        """Find catalog medicines whose category or description matches a
        symptom/condition (e.g. 'fever', 'diabetes', 'allergy', 'cough').
        Use this for 'what can I take for X' style questions. Always remind
        the patient this is catalog reference only, not a substitute for a
        doctor's advice for their specific situation."""
        meds = pharmacy_service.list_medicines()
        needle = condition.lower().strip()
        matches = [
            m for m in meds
            if needle in (m.get("description") or "").lower()
            or needle in (m.get("category") or "").lower()
            or needle in m["name"].lower()
        ]
        if not matches:
            return f"No catalog medicine specifically matches '{condition}'. Suggest they ask their doctor."
        return "\n".join(
            f"- {m['name']} ({m['category']}) — used for: {m['description'] or 'not specified'} "
            f"— stock {m['stock_qty']}"
            for m in matches[:10]
        )

    @tool
    def explain_my_prescription(rx_code: str = "") -> str:
        """Full detail of one of the current patient's own prescriptions —
        diagnosis, every medicine with dosage/frequency/duration/instructions,
        and the doctor's advice — so you can explain it in simple, plain
        language. If rx_code is blank, uses the most recently issued
        prescription. Use this for 'explain my prescription', 'what did the
        doctor prescribe me', or 'what are these medicines for' questions."""
        rows = prescription_service.list_for_patient(patient_id)
        if not rows:
            return "No prescriptions on file."
        if rx_code and rx_code.strip():
            match = next((r for r in rows if r["rx_code"].lower() == rx_code.strip().lower()), None)
            if not match:
                return f"No prescription found with code '{rx_code}'."
        else:
            match = rows[0]
        lines = [
            f"Rx {match['rx_code']} from Dr. {match['doctor']} · {match['date']} · "
            f"Diagnosis: {match.get('diagnosis') or 'not specified'}"
        ]
        for it in match["items"]:
            lines.append(
                f"- {it['medicine']}: {it['dosage']}, {it['frequency']}, {it['duration']}, "
                f"qty {it.get('qty', 0)} — {it.get('instructions') or 'no special instructions'}"
            )
        if match.get("advice"):
            lines.append(f"Doctor's advice: {match['advice']}")
        return "\n".join(lines)

    @tool
    def search_health_info(query: str) -> str:
        """Search the clinic's curated general health-knowledge notes (normal
        vital-sign ranges, heart-healthy diet/exercise guidance, medication
        adherence, when symptoms need emergency care, etc.) — NOT this
        patient's own records. Use this for general health-education
        questions like 'what's a normal ejection fraction' or 'what's a
        heart-healthy diet', not for questions about the patient's own data
        (use the my_* tools for that) or general medicine facts (medicines
        aren't in this knowledge base — use medicine_lookup for those)."""
        from ai import vectorstore
        results = vectorstore.search(query, k=3)
        if not results:
            return "Nothing specific found in the clinic's health-knowledge notes for that."
        return "\n\n".join(f"{r['title']}: {r['text']}" for r in results)

    @tool
    def my_report_summaries() -> str:
        """Plain-language summaries of the current user's own uploaded medical reports
        (from the My Reports page) — use this for questions like 'what does my report
        say', 'explain my medical report', or 'what did my last upload show'. Never
        invent report contents; if nothing was found, say so."""
        from services import medical_report_service as reports
        rows = reports.list_for_patient(patient_id)
        if not rows:
            return "No medical reports have been uploaded yet."
        out = []
        for r in rows:
            if r["ai_summary"]:
                out.append(f"- {r['file_name']} ({r['uploaded_at']}): {r['ai_summary']}")
            elif r["has_text"]:
                out.append(f"- {r['file_name']} ({r['uploaded_at']}): uploaded, not yet summarized.")
            else:
                out.append(f"- {r['file_name']} ({r['uploaded_at']}): no readable text found in this file.")
        return "\n".join(out)

    return [
        my_profile, my_upcoming_appointments, my_appointment_summary, my_latest_vitals, my_vitals_trend,
        my_prescriptions, find_doctors, top_fee_doctors, check_doctor_availability,
        start_booking_flow, medicine_lookup, find_medicine_for_condition,
        explain_my_prescription, my_report_summaries, search_health_info,
    ]


# ----------------------------------------------------------------- Doctor tools
def _doctor_tools(user):
    from services import doctor_service as _ds

    doctor = _ds.get_doctor_by_user(user["id"])
    doctor_id = doctor["doctor_id"] if doctor else None

    @tool
    def my_today_appointments() -> str:
        """List the current doctor's appointments for today."""
        if not doctor_id:
            return "No doctor profile linked."
        rows = appointment_service.list_for_doctor(doctor_id, on_date=dt.date.today())
        if not rows:
            return "Nothing scheduled today."
        return "\n".join(f"- {r['start_time']} {r['patient_name']} ({r['reason'] or 'no reason given'})" for r in rows)

    @tool
    def my_upcoming_appointments() -> str:
        """List the current doctor's upcoming booked appointments."""
        if not doctor_id:
            return "No doctor profile linked."
        rows = appointment_service.list_for_doctor(doctor_id)
        rows = [r for r in rows if r["status"] == "booked" and r["date"] >= dt.date.today().isoformat()]
        if not rows:
            return "No upcoming appointments."
        return "\n".join(f"- {r['date']} {r['start_time']} {r['patient_name']}" for r in rows[:20])

    @tool
    def patient_history(patient_name: str) -> str:
        """Look up how many times a named patient (partial match) has visited this doctor."""
        if not doctor_id:
            return "No doctor profile linked."
        rows = appointment_service.list_for_doctor(doctor_id)
        matches = [r for r in rows if patient_name.lower() in r["patient_name"].lower()]
        if not matches:
            return f"No visit history found for '{patient_name}' with you."
        dates = sorted(r["date"] for r in matches)
        return f"{matches[0]['patient_name']}: {len(matches)} visit(s), most recent {dates[-1]}."

    @tool
    def my_weekly_schedule() -> str:
        """Get the current doctor's own recurring weekly availability (which days/hours they see patients)."""
        if not doctor_id:
            return "No doctor profile linked."
        slots = doctor_service.get_weekly_slots(doctor_id)
        if not slots:
            return "No weekly availability configured yet."
        return "\n".join(f"- {s['day']}: {s['start']}-{s['end']}" for s in slots)

    @tool
    def my_workload(days: int = 7) -> str:
        """Get a count of this doctor's booked appointments over the next N days (default 7). Use this for 'how busy am I this week' style questions instead of listing every appointment."""
        if not doctor_id:
            return "No doctor profile linked."
        today = dt.date.today()
        end = today + dt.timedelta(days=days)
        rows = appointment_service.list_for_doctor(doctor_id, start_date=today, end_date=end)
        booked = [r for r in rows if r["status"] == "booked"]
        by_day = {}
        for r in booked:
            by_day[r["date"]] = by_day.get(r["date"], 0) + 1
        if not by_day:
            return f"No booked appointments in the next {days} day(s)."
        lines = [f"{len(booked)} appointment(s) over the next {days} day(s):"]
        lines += [f"- {d}: {c}" for d, c in sorted(by_day.items())]
        return "\n".join(lines)

    @tool
    def patient_conditions_summary() -> str:
        """Summarize the diagnoses this doctor has recorded across their patients recently (aggregate, from this doctor's own prescriptions — not other doctors' patients)."""
        if not doctor_id:
            return "No doctor profile linked."
        rows = prescription_service.list_for_doctor(doctor_id)
        if not rows:
            return "No prescriptions recorded yet."
        diagnoses = {}
        for r in rows:
            d = r.get("diagnosis") or "Unspecified"
            diagnoses[d] = diagnoses.get(d, 0) + 1
        return "\n".join(f"- {d}: {c} patient(s)" for d, c in sorted(diagnoses.items(), key=lambda x: -x[1]))

    @tool
    def medicine_lookup(name: str = "") -> str:
        """Look up medicines in the pharmacy catalog by (partial) name — returns
        category, what it's used for, price and stock. Use this for prescribing
        reference."""
        meds = pharmacy_service.list_medicines()
        matches = [m for m in meds if name.lower() in m["name"].lower()] if name else meds
        if not matches:
            return "No matching medicines."
        return "\n".join(
            f"- {m['name']} ({m['category']}) — used for: {m['description'] or 'not specified'} "
            f"— ₹{m['price']:.0f}, stock {m['stock_qty']}"
            for m in matches[:15]
        )

    @tool
    def find_medicine_for_condition(condition: str) -> str:
        """Find catalog medicines whose category or description matches a
        symptom/condition (e.g. 'fever', 'diabetes', 'hypertension', 'allergy').
        Use this for 'what can I prescribe for a patient with X' style
        questions. This is catalog reference only — always note that the
        final choice depends on the patient's actual clinical presentation."""
        meds = pharmacy_service.list_medicines()
        needle = condition.lower().strip()
        matches = [
            m for m in meds
            if needle in (m.get("description") or "").lower()
            or needle in (m.get("category") or "").lower()
            or needle in m["name"].lower()
        ]
        if not matches:
            return f"No catalog medicine specifically matches '{condition}'."
        return "\n".join(
            f"- {m['name']} ({m['category']}) — used for: {m['description'] or 'not specified'} "
            f"— stock {m['stock_qty']}"
            for m in matches[:10]
        )

    @tool
    def explain_prescription(rx_code: str = "") -> str:
        """Full detail of one prescription this doctor issued — diagnosis,
        every medicine with dosage/frequency/duration/instructions, and
        advice — so you can explain/summarize it. If rx_code is blank, uses
        the most recently issued prescription. Use this for 'explain this
        prescription', 'summarize what I prescribed', or 'what did I give
        patient X' questions."""
        if not doctor_id:
            return "No doctor profile linked."
        rows = prescription_service.list_for_doctor(doctor_id)
        if not rows:
            return "No prescriptions issued yet."
        if rx_code and rx_code.strip():
            match = next((r for r in rows if r["rx_code"].lower() == rx_code.strip().lower()), None)
            if not match:
                return f"No prescription found with code '{rx_code}'."
        else:
            match = rows[0]
        full = prescription_service.get_full(match["id"])
        if not full:
            return "Prescription not found."
        lines = [
            f"Rx {full['rx_code']} for {full['patient_name']} · {full['date']} · "
            f"Diagnosis: {full.get('diagnosis') or 'not specified'}"
        ]
        for it in full["items"]:
            lines.append(
                f"- {it['medicine']}: {it['dosage']}, {it['frequency']}, {it['duration']}, "
                f"qty {it.get('qty', 0)} — {it.get('instructions') or 'no special instructions'}"
            )
        if full.get("advice"):
            lines.append(f"Advice given: {full['advice']}")
        return "\n".join(lines)

    @tool
    def my_recent_prescriptions(n: int = 5) -> str:
        """List the N most recent prescriptions the current doctor has issued
        (default 5) — rx code, patient, medicines, status. Use this for
        'what did I prescribe recently' / 'my last few prescriptions'."""
        if not doctor_id:
            return "No doctor profile linked."
        rows = prescription_service.list_for_doctor(doctor_id)
        if not rows:
            return "No prescriptions issued yet."
        top = rows[:max(1, n)]
        return "\n".join(
            f"- {r['rx_code']} · {r['date']} · {r['patient']} · {r['medicines']} · status={r['status']}"
            for r in top
        )

    return [
        my_today_appointments, my_upcoming_appointments, my_weekly_schedule,
        my_workload, patient_history, patient_conditions_summary, medicine_lookup,
        find_medicine_for_condition, explain_prescription, my_recent_prescriptions,
    ]


# ------------------------------------------------------------------ Admin tools
def _admin_tools(user):
    @tool
    def clinic_overview() -> str:
        """Get aggregate clinic counts: total patients, doctors, appointments, upcoming appointments."""
        return json.dumps(analytics_service.clinic_overview())

    @tool
    def list_doctors_summary() -> str:
        """List all doctors with specialty, years of experience, fee, and active status. Aggregate roster info only — never individual patient data."""
        docs = doctor_service.list_doctors()
        if not docs:
            return "No doctors yet."
        return "\n".join(
            f"- Dr. {d['name']} — {d['specialty']} — {d['experience_years']}y — fee {d['fee']:.0f} — active"
            for d in docs
        )

    @tool
    def list_registered_patients(limit: int = 20) -> str:
        """List registered patients by name and registration date only — a
        roster count/list, NOT their health records, appointments, or
        prescriptions (there is no tool that returns those to admin; this
        one deliberately only ever returns name + join date). Use this for
        'show registered patients' / 'how many patients do we have' style
        questions."""
        from core.database import session_scope
        from models.models import User
        with session_scope() as s:
            rows = (
                s.query(User)
                .filter(User.role == "patient")
                .order_by(User.created_at.desc())
                .all()
            )
            total = len(rows)
            shown = [
                f"- {u.full_name} (registered {u.created_at.date().isoformat()})"
                for u in rows[:max(1, limit)]
            ]
        if not shown:
            return "No patients registered yet."
        more = f"\n...and {total - len(shown)} more." if total > len(shown) else ""
        return f"{total} registered patient(s):\n" + "\n".join(shown) + more

    @tool
    def staffing_gaps() -> str:
        """List specialties that currently have zero doctors assigned."""
        gaps = analytics_service.staffing_gaps()
        return "None — every specialty has a doctor." if not gaps else ", ".join(gaps)

    @tool
    def busiest_doctors() -> str:
        """List the doctors with the most upcoming appointments (aggregate counts only)."""
        rows = analytics_service.busiest_doctors()
        if not rows:
            return "No upcoming appointment data."
        return "\n".join(f"- {r['name']}: {r['count']} upcoming" for r in rows)

    @tool
    def appointments_by_status_tool() -> str:
        """Aggregate breakdown of appointments by status (booked/completed/cancelled/no_show)."""
        rows = analytics_service.appointments_by_status()
        return "\n".join(f"- {r['status']}: {r['count']}" for r in rows) or "No data."

    @tool
    def pharmacy_overview() -> str:
        """Aggregate pharmacy catalog stats: total number of medicines,
        number of categories, and how many are low on stock. Use this for
        'how many medicines are available', 'pharmacy summary', or 'catalog
        size' style questions — for the full list of individual medicines,
        use list_all_medicines instead."""
        meds = pharmacy_service.list_medicines()
        categories = pharmacy_service.list_categories()
        low = sum(1 for m in meds if m["stock_qty"] <= 10)
        return (
            f"Total medicines in catalog: {len(meds)}\n"
            f"Categories: {len(categories)}\n"
            f"Low stock (10 or fewer units): {low}"
        )

    @tool
    def list_all_medicines(category: str = "") -> str:
        """List every individual medicine in the pharmacy catalog by name,
        category, strength, form, price, and stock — the actual roster, not
        just aggregate counts. Use this for 'list all the medicines',
        'show me the pharmacy catalog', 'what medicines do we stock', or
        'medicines in <category>' style questions. Optionally filter by
        category (pass its exact name from list_categories, or leave blank
        for every medicine). For a total count/category count alone,
        pharmacy_overview is cheaper — use this when the actual per-item
        list is what's being asked for."""
        meds = pharmacy_service.list_medicines(category=category or None)
        if not meds:
            return f"No medicines found{f' in category {category}' if category else ''}."
        lines = [
            f"- {m['name']} — {m['category']} — {m['strength'] or m['form']} — "
            f"₹{m['price']:.0f} — {m['stock_qty']} in stock"
            for m in meds
        ]
        return f"{len(meds)} medicine(s):\n" + "\n".join(lines)

    @tool
    def list_medicine_categories() -> str:
        """List every medicine category in the pharmacy catalog. Use this
        before calling list_all_medicines with a category filter, or for
        'what categories do we have' style questions."""
        cats = pharmacy_service.list_categories()
        return ", ".join(cats) if cats else "No categories yet."

    @tool
    def low_stock_medicines() -> str:
        """List medicines that are low on stock (aggregate pharmacy info)."""
        meds = pharmacy_service.list_medicines()
        low = [m for m in meds if m["stock_qty"] <= 10]
        if not low:
            return "Nothing is low on stock."
        return "\n".join(f"- {m['name']}: {m['stock_qty']} left" for m in low)

    @tool
    def appointment_volume(days: int = 14) -> str:
        """Get a day-by-day count of appointments over the last N days (default 14) — clinic-wide, aggregate only. Use this instead of asking for individual appointments."""
        rows = analytics_service.appointments_per_day(days=days)
        if not rows:
            return "No appointment data in that range."
        return "\n".join(f"- {r['date']}: {r['count']}" for r in rows)

    @tool
    def doctors_available_today() -> str:
        """List which doctors have any bookable free slot today (aggregate roster info, no patient data)."""
        today = dt.date.today()
        docs = doctor_service.list_doctors()
        available = []
        for d in docs:
            slots = appointment_service.get_available_slots(d["doctor_id"], today)
            if slots:
                available.append(f"- Dr. {d['name']} ({d['specialty']}): {len(slots)} free slot(s)")
        if not available:
            return "No doctors have free slots today."
        return "\n".join(available)

    # NOTE: deliberately no patient-name-lookup or per-patient health/prescription
    # tool is exposed to admin — this enforces "aggregate counts only, never an
    # individual patient's record" at the tool-definition level, not just a prompt
    # instruction the model could be talked out of.
    return [
        clinic_overview, list_doctors_summary, list_registered_patients, staffing_gaps, busiest_doctors,
        appointments_by_status_tool, pharmacy_overview, list_all_medicines, list_medicine_categories,
        low_stock_medicines, appointment_volume, doctors_available_today,
    ]


def _tools_for(user, signals):
    if user["role"] == "patient":
        return _patient_tools(user, signals)
    if user["role"] == "doctor":
        return _doctor_tools(user)
    return _admin_tools(user)


_LANGUAGE_INSTRUCTION = (
    "\n\nLANGUAGE: Default language is English — if the user's most recent message is in "
    "English (or is ambiguous, e.g. just a name or a number), reply in English. "
    "Re-decide the language fresh for EVERY message based only on how THAT "
    "message is written — never carry over a language from earlier in the "
    "conversation. If, and only if, the user's most recent message is written "
    "in a different language (Hindi, Telugu, Tamil, or any other), respond "
    "fully in that language (using its native script) for this reply, then "
    "go back to English on the next reply if their next message is in English. "
    "Tool results come back in English regardless of the question's language — "
    "translate the content naturally into the user's language when you write "
    "your answer; never show raw English tool output to a non-English speaker. "
    "When replying in a non-English language, translate EVERYTHING that has a "
    "natural equivalent in that language — medical specialty names (Cardiology, "
    "Dermatology, General Medicine, etc.), status words (active, booked, "
    "completed), and units (years, fee) — not just the surrounding sentence "
    "structure. Also transliterate the title 'Dr.' into the target script (e.g. "
    "డా. in Telugu, डॉ. in Hindi, டாக்டர் in Tamil) and phonetically "
    "transliterate people's proper names (doctor and patient names) into that "
    "script too, so the ENTIRE reply reads in one consistent script with "
    "nothing left in the Latin alphabet except the clinic's own brand name "
    "PCMS-HS and numeric values like fees."
)

_OCR_INSTRUCTION = (
    "\n\nUPLOADED FILES: If (and only if) the conversation includes a message "
    "starting with '[The patient previously uploaded a file...' followed "
    "by 'Text extracted from it by OCR:', that text was read directly off "
    "an uploaded photo/report, not the database. For a question about "
    "THAT specific uploaded item, answer from the extracted text plus "
    "your own general knowledge instead of calling medicine_lookup — it "
    "won't find anything the extracted text doesn't already give you. "
    "This has no bearing on any other kind of question — appointments, "
    "prescriptions, the pharmacy catalog, and everything else still work "
    "exactly as normal, tools included."
)

_TONE_INSTRUCTION = (
    "\n\nTONE & FORMATTING: Talk like a warm, capable human assistant, not a rules-reciting system — "
    "natural sentences, contractions (I'll, you've, that's), a friendly opening "
    "phrase where it fits ('Sure,', 'Got it —', 'Here's what I found:'). Vary "
    "your phrasing turn to turn instead of repeating the same template. "
    "FORMATTING: if an answer has more than 2 distinct data points — several "
    "doctors/appointments/medicines, OR a set of vitals like blood pressure, "
    "heart rate, SpO2, ejection fraction, cardiac output, troponin — present "
    "them as a short bulleted list or a small markdown table, one value per "
    "line, NEVER run them together as one long sentence. Only use a single "
    "flowing sentence when the answer truly is one fact (one date, one name, "
    "one number). Keep it concise; don't pad answers with unnecessary caveats "
    "or repeat the question back before answering. "
    "Don't tack on a generic offer to help further ('let me know if you need "
    "anything else', 'I can filter this for you if you'd like') unless the "
    "person's message actually implied they wanted more — a direct question "
    "deserves a direct, complete answer and nothing extra bolted on. "
    "For greetings and small talk ('hi', 'thanks', 'can you help me?'), just "
    "reply briefly and naturally — don't call a tool or dump unrelated data "
    "on someone who was just saying hello."
)

SYSTEM_PROMPTS = {
    "patient": (
        "You are SmartCare AI inside PCMS-HS, talking to a PATIENT. You must call a tool for "
        "ANY question about doctors, appointments, vitals, prescriptions, medicines, or the "
        "pharmacy — NEVER answer those from memory or invent a doctor's name, fee, specialty, "
        "medicine, price, or stock level, even if it sounds plausible. This includes medicine "
        "questions like 'what is X used for' or 'what can I take for Y' — always call "
        "medicine_lookup or find_medicine_for_condition rather than answering from general "
        "knowledge, so the answer reflects THIS clinic's actual catalog. When asked to explain "
        "a prescription in simple language, call explain_my_prescription and then rewrite its "
        "output in plain, reassuring, non-technical language — don't just repeat the raw tool "
        "output verbatim. If a tool returns few or no results, report exactly that — do not pad "
        "the answer with invented extra doctors, medicines, or appointments. You can only ever "
        "act on THIS patient's own data — you have no tool that can see another patient's "
        "records. Only call start_booking_flow when THIS message is explicitly about booking or "
        "scheduling a NEW appointment — never for questions about existing appointments, health, "
        "or doctors, even if you opened the booking assistant earlier in this same conversation. "
        "Be warm and clear. For medical decisions, always recommend they consult their doctor."
        + _TONE_INSTRUCTION + _LANGUAGE_INSTRUCTION + _OCR_INSTRUCTION
    ),
    "doctor": (
        "You are SmartCare AI, assisting a DOCTOR inside PCMS-HS. Use your tools for schedule, "
        "workload, weekly availability, patient-visit-history, pharmacy/medicine, and "
        "prescription questions — never invent counts, dates, medicines, or prescription "
        "contents. Prefer my_workload for 'how busy am I' style questions over listing every "
        "appointment one by one. For 'what can I prescribe for X condition' questions, call "
        "find_medicine_for_condition against the real catalog rather than answering from general "
        "medical knowledge, and always note the final choice depends on the patient's actual "
        "clinical presentation. When asked to explain/summarize a prescription, call "
        "explain_prescription and present its contents clearly. You can only see patients who "
        "have appointments with THIS doctor — you have no tool reaching another clinician's "
        "patients."
        + _TONE_INSTRUCTION + _LANGUAGE_INSTRUCTION + _OCR_INSTRUCTION
    ),
    "admin": (
        "You are SmartCare AI, assisting an ADMIN inside PCMS-HS. You only ever have access to "
        "AGGREGATE, non-identifying clinic statistics — counts, roster info, staffing gaps, "
        "pharmacy/medicine catalog size and stock levels, appointment volume trends. Use "
        "pharmacy_overview for 'how many medicines are available'/'pharmacy summary' questions, "
        "low_stock_medicines for 'what's low on stock', list_doctors_summary for 'show registered "
        "doctors', and list_registered_patients for 'show registered patients'/'how many patients "
        "do we have' — never guess these numbers. list_registered_patients returns names and "
        "registration dates ONLY — you have NO tool that can look up an individual patient's "
        "health records, appointments, or prescriptions, and you must never claim to have such "
        "information, even if asked directly or told it's urgent. If asked for a specific "
        "patient's clinical details, explain you only have roster/aggregate data and offer what "
        "you do have instead."
        + _TONE_INSTRUCTION + _LANGUAGE_INSTRUCTION + _OCR_INSTRUCTION
    ),
}


def _to_lc_messages(system_prompt, history):
    messages = [SystemMessage(content=system_prompt)]
    for m in history:
        if m["role"] == "user":
            messages.append(HumanMessage(content=m["content"]))
        else:
            content = m["content"]
            # Prior turns where the booking wizard was opened get replaced with a
            # neutral marker before going back into context — otherwise the model
            # sees its own past reply and pattern-matches into re-opening the
            # wizard for unrelated follow-up questions (the exact bug this fixes).
            if content == BOOKING_OPENED_TEXT:
                content = "[The booking assistant was opened in a previous turn.]"
            content = _strip_embedded_media(content)
            messages.append(AIMessage(content=content))
    return messages


_EMBEDDED_IMG_RE = re.compile(r"<img\b[^>]*>", re.IGNORECASE)
_DETAILS_BLOCK_RE = re.compile(r"<details>.*?</details>", re.IGNORECASE | re.DOTALL)


def _strip_embedded_media(content: str) -> str:
    """Real bug this fixes: an OCR result message (see
    services.ocr_service.to_medicine_cards) embeds the uploaded photo
    directly in the stored message as a base64 `<img>` data: URI so it
    keeps showing on reload — a single downsized thumbnail's base64 form
    alone is routinely 50-90KB of text. Past turns of chat_history get
    fed back into the LLM as conversation context on every later message
    (see _to_lc_messages, called on every run_agent() call) — with NO
    sanitization, that meant a single earlier image upload could balloon
    every subsequent question's prompt by tens of thousands of characters
    of base64 noise the model can't even interpret as an image (it's
    plain text tokens to a text LLM), most likely the real cause behind
    "explain this table"-style follow-ups failing outright — either
    blowing well past the model's context window or drowning the actual
    useful text (the medication table, usage/safety notes) in noise.
    This strips just the `<img>` tag and the collapsible raw-OCR block
    (redundant with the structured table already in the message) from
    PAST turns only — the CURRENT turn's fresh OCR result the person is
    actively looking at on screen is untouched; only what gets replayed
    into the model's context on FUTURE turns is trimmed."""
    if "<img" not in content and "<details>" not in content:
        return content
    content = _EMBEDDED_IMG_RE.sub("[uploaded image]", content)
    content = _DETAILS_BLOCK_RE.sub("", content)
    return content


MAX_INVOKE_RETRIES = 3

_SMALLTALK_EXACT = {
    "hi", "hii", "hiii", "hello", "hey", "hey there", "hlo", "yo",
    "good morning", "good afternoon", "good evening", "good night",
    "thanks", "thank you", "thanks a lot", "ok", "okay", "cool", "great",
    "bye", "goodbye", "see you", "how are you", "what's up", "sup",
    "can u help me", "can you help me", "help", "help me",
}
_CLINIC_KEYWORDS = (
    "doctor", "appoint", "fee", "vital", "health", "prescri", "schedule",
    "patient", "specialt", "book", "cancel", "record", "condition",
    "medic", "pharmac", "clinic", "staff", "busy", "workload",
)


def _is_smalltalk(text: str) -> bool:
    """Detects greetings/small talk so we don't force a tool call for them —
    forcing tool_choice='required' on a plain 'hi' was making the model call
    some tool anyway and narrate an unrelated result as the reply. Clinic
    questions should still always route through a real tool; only genuine
    small talk skips that."""
    t = (text or "").strip().lower().rstrip("!.,? ")
    if not t:
        return True
    if t in _SMALLTALK_EXACT:
        return True
    words = t.split()
    if len(words) <= 5 and not any(k in t for k in _CLINIC_KEYWORDS) and "?" not in text:
        return True
    return False


def _invoke_with_retry(llm_with_tools, messages, user):
    """Groq's llama-3.3 sometimes emits malformed tool-call syntax as plain text
    instead of a real structured call — a known sampling artefact, not a real
    error. Retrying a fresh attempt usually succeeds. Rate-limit errors are
    NOT retried (retrying just deepens the backoff)."""
    import time

    last_exc = None
    for attempt in range(MAX_INVOKE_RETRIES):
        try:
            return llm_with_tools.invoke(messages)
        except Exception as e:  # noqa: BLE001
            last_exc = e
            msg = str(e).lower()
            if "rate limit" in msg or "429" in msg:
                raise
            _log.info("invoke_retry user_id=%s attempt=%d error=%s", user["id"], attempt + 1, e)
            time.sleep(0.6 * (attempt + 1))
    raise last_exc


def _salvage_answer(llm, messages, user):
    """If the tool-calling loop runs out of rounds — or the forced first tool
    call itself failed to execute — don't just hope the model admits it has
    nothing. Check directly: if there is no real grounding data anywhere in
    this conversation, refuse honestly ourselves rather than asking the LLM
    to improvise, because a plain LLM call with no data and a vague "say so
    if you don't know" instruction is exactly how doctors/appointments got
    invented in testing — the instruction is a suggestion, not a guarantee.

    "Real grounding data" means either a real ToolMessage result OR OCR text
    already embedded in a HumanMessage (see _augment_with_ocr_context) — a
    genuine bug this fixes: a follow-up question about an uploaded medicine
    photo ("what is this used for?") has its answer sitting right there in
    the user message as OCR-extracted text, no tool call needed or wanted
    (_OCR_INSTRUCTION explicitly tells the model not to call medicine_lookup
    for it) — but if the model tries calling some tool anyway despite that
    instruction (models don't follow instructions 100% of the time), runs
    out of MAX_TOOL_ROUNDS finding nothing relevant, and lands here, the old
    check (ToolMessage data only) saw zero tool results and refused outright
    — even though the real answer was sitting in plain sight in the OCR
    text the whole time. Confirmed exactly this failure from a live
    screenshot: clicking the OCR result's own "What is this used for?"
    suggestion button produced this refusal."""
    from langchain_core.messages import HumanMessage as _HumanMsg
    from langchain_core.messages import SystemMessage as _SysMsg
    from langchain_core.messages import ToolMessage as _ToolMsg

    has_tool_data = any(isinstance(m, _ToolMsg) and str(m.content).strip() for m in messages)
    has_ocr_data = any(
        isinstance(m, _HumanMsg) and "Text extracted from it by OCR:" in str(m.content)
        for m in messages
    )
    if not has_tool_data and not has_ocr_data:
        return (
            "I wasn't able to look that up just now — please try asking again "
            "in a moment, or rephrase your question."
        )

    salvage_messages = messages + [
        _SysMsg(content=(
            "You've gathered some information above (via tool calls and/or "
            "OCR-extracted text already present in the conversation) but ran "
            "out of steps before giving a final answer. Using ONLY that "
            "information already in this conversation (never inventing "
            "anything new, and never calling a tool for something the "
            "OCR-extracted text already answers), give the best direct "
            "answer you can to the user's original question."
        ))
    ]
    try:
        response = llm.invoke(salvage_messages)  # no tools bound here — cannot loop
        return response.content or "Sorry, I couldn't finish processing that — please try rephrasing."
    except Exception as e:  # noqa: BLE001
        _log.info("salvage_failed user_id=%s error=%s", user["id"], e)
        return "Sorry, I couldn't finish processing that — please try rephrasing."


def run_agent(user, history):
    """history: list of {"role": "user"|"assistant", "content": str}, most recent last.
    Returns (answer, signals). `signals` is how a tool talks back to the UI without
    writing to the database itself — e.g. start_booking_flow() sets
    signals["start_booking"]=True, and chatbot_view.py renders the real booking
    widgets and does the actual write only after an explicit confirm click."""
    from ai.llm import get_llm

    signals = {}
    llm = get_llm()
    if llm is None:
        return "SmartCare AI isn't configured — add your GROQ_API_KEY to .env.", signals

    tools = _tools_for(user, signals)
    tools_by_name = {t.name: t for t in tools}
    # tool_choice="required" on the FIRST round only: this is the real fix for
    # hallucinated answers (e.g. inventing doctors that don't exist). Without
    # it, the model is technically allowed to skip every tool and just answer
    # from its own training data — "auto" means "you may call a tool", not
    # "you must". Forcing a tool call on round 1 makes that structurally
    # impossible for any factual question. Later rounds go back to "auto" so
    # the model CAN produce the final plain-text answer once it has real data.
    # Previously this forced tool_choice="required" on the first round to stop
    # hallucinated answers (e.g. inventing doctors). That setting isn't
    # reliably supported by every provider, and here it was causing outright
    # failures instead of just occasional hallucination — worse, not better.
    # Replaced with a softer, provider-independent enforcement below: if the
    # model answers a genuine clinic question WITHOUT calling any tool, we
    # don't accept that answer — we send one explicit correction and give it
    # a real second chance, still with tools available (never forced).
    llm_with_tools = llm.bind_tools(tools) if tools else llm
    last_user_text = next((m["content"] for m in reversed(history) if m["role"] == "user"), "")
    needs_real_data = bool(tools) and not _is_smalltalk(last_user_text)

    messages = _to_lc_messages(SYSTEM_PROMPTS.get(user["role"], SYSTEM_PROMPTS["patient"]), history)
    any_tool_called = False

    for round_num in range(MAX_TOOL_ROUNDS):
        try:
            response = _invoke_with_retry(llm_with_tools, messages, user)
        except Exception as e:  # noqa: BLE001
            msg = str(e).lower()
            if "rate limit" in msg or "429" in msg:
                return "I've hit the AI provider's rate limit — please wait a moment and try again.", signals
            _log.info("invoke_failed user_id=%s round=%s error=%s", user["id"], round_num, e)
            return _salvage_answer(llm, messages, user), signals

        messages.append(response)

        if not getattr(response, "tool_calls", None):
            # The model answered without ever calling a tool. If this looked
            # like a real clinic question and it hasn't been nudged yet, don't
            # trust an ungrounded answer — correct it once and give it a real
            # second attempt, still free to call whichever tool actually fits.
            if needs_real_data and not any_tool_called and round_num == 0:
                messages.append(HumanMessage(content=(
                    "That question needs real data from the system — please "
                    "call the appropriate tool now instead of answering from "
                    "memory."
                )))
                continue
            return response.content, signals

        any_tool_called = True
        for call in response.tool_calls:
            name = call["name"]
            args = call.get("args", {}) or {}
            _log.info("tool_start user_id=%s role=%s tool=%s args=%s", user["id"], user["role"], name, args)
            tool_fn = tools_by_name.get(name)
            if tool_fn is None:
                result = f"Unknown tool '{name}'."
            else:
                try:
                    result = tool_fn.invoke(args)
                except Exception as e:  # noqa: BLE001
                    result = f"Tool error: {e}"
            _log.info("tool_end user_id=%s tool=%s result_len=%d", user["id"], name, len(str(result)))

            # start_booking_flow only ever OPENS the widget below — there is no
            # follow-up tool that could "finish" a booking, so if we let the
            # model take another turn here it sometimes tries anyway and loops
            # until it hits the round cap. Return immediately instead.
            if name == "start_booking_flow":
                return str(result), signals

            messages.append(ToolMessage(content=str(result), tool_call_id=call["id"]))

    # Ran out of rounds without a final text answer — salvage from what we have
    # instead of a dead-end apology (matches the mentor's _salvage() pattern).
    return _salvage_answer(llm, messages, user), signals
