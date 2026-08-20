"""Appointments: Book / Calendar / My appointments — used by the Patient
sidebar (booking for themselves)."""
import datetime as dt

import streamlit as st

from services import appointment_service, doctor_service
from views.components import brand_header, panel, status_badge


def render(user):
    with panel():
        brand_header("Appointments", "Book a slot and track your visits")

    tab_book, tab_calendar, tab_mine = st.tabs(["Book", "Calendar", "My appointments"])

    with tab_book:
        _book_tab(user)
    with tab_calendar:
        _calendar_tab(user)
    with tab_mine:
        _my_appointments_tab(user)


def _book_tab(user):
    specialties = doctor_service.list_specialties()
    c1, c2, c3 = st.columns(3)

    with c1:
        sp_names = [s["name"] for s in specialties]
        sp_name = st.selectbox("Specialty", sp_names, key="book_specialty") if sp_names else None
    specialty_id = next((s["id"] for s in specialties if s["name"] == sp_name), None) if sp_name else None

    with c2:
        docs = doctor_service.list_doctors(specialty_id=specialty_id)
        doc_labels = [f"Dr. {d['name']} — ₹{d['fee']:.0f} · {d['experience_years']}y" for d in docs]
        chosen = st.selectbox("Doctor", doc_labels, key="book_doctor") if doc_labels else None
    doctor = docs[doc_labels.index(chosen)] if chosen else None

    with c3:
        on_date = st.date_input("Date", value=dt.date.today(), key="book_date")

    if not doctor:
        st.info("No doctors found for that specialty yet.")
        return

    slots = appointment_service.get_available_slots(doctor["doctor_id"], on_date)
    if not slots:
        st.warning("No free slots on that date. Try another day.")
        return

    st.write("**Available times**")
    reason = st.text_input("Reason for visit (optional)", key="book_reason")
    cols = st.columns(6)
    for i, slot in enumerate(slots):
        with cols[i % 6]:
            if st.button(slot, key=f"slot_{slot}"):
                ok, msg = appointment_service.book_appointment(
                    user["id"], doctor["doctor_id"], on_date, slot, reason=reason,
                )
                if ok:
                    st.success(msg)
                    st.rerun()
                else:
                    st.error(msg)


def _calendar_tab(user):
    import datetime as dt
    from views.components import calendar_grid, calendar_nav, month_calendar

    mode = st.selectbox("View", ["Day", "Week", "Month"], index=1, key="pat_cal_mode")
    ref_date = calendar_nav("patient_cal_offset", mode)

    appts = appointment_service.list_for_patient(user["id"])
    events = [
        {
            "date": dt.date.fromisoformat(a["date"]),
            "start_time": dt.datetime.strptime(a["start_time"], "%H:%M").time(),
            "status": a["status"],
            "label": f"Dr. {a['doctor_name']}",
        }
        for a in appts
    ]

    if mode == "Day":
        st.caption(f"**{ref_date.strftime('%A, %d %B %Y')}**")
        calendar_grid(events, [ref_date])
    elif mode == "Month":
        st.caption(f"**{ref_date.strftime('%B %Y')}**")
        month_calendar(events, ref_date.year, ref_date.month)
    else:
        week_end = ref_date + dt.timedelta(days=6)
        st.caption(f"**{ref_date.strftime('%d %b')} – {week_end.strftime('%d %b %Y')}**")
        calendar_grid(events, [ref_date + dt.timedelta(days=i) for i in range(7)])


@st.dialog("Cancel this appointment?")
def _confirm_cancel_dialog(user, appt):
    """A real confirmation step before an irreversible action — clicking
    'Cancel' used to cancel the appointment immediately with zero
    confirmation, a genuine gap for a destructive action (Phase 29's own
    explicit example). st.dialog blocks the rest of the page until the
    person explicitly confirms or backs out, which a two-button inline row
    can't guarantee (a stray extra click on a fast double-tap could hit
    both buttons before a rerender)."""
    st.write(
        f"You're about to cancel your appointment with **Dr. {appt['doctor_name']}** "
        f"({appt['specialty']}) on **{appt['date']} at {appt['start_time']}**."
    )
    st.caption("This can't be undone from here — you'd need to book a new appointment.")
    c1, c2 = st.columns(2)
    with c1:
        if st.button("Keep appointment", width="stretch"):
            st.rerun()
    with c2:
        if st.button("Yes, cancel it", type="primary", width="stretch"):
            ok, msg = appointment_service.cancel_appointment(appt["id"], user["id"])
            st.session_state["_cancel_result"] = (ok, msg)
            st.rerun()


def _my_appointments_tab(user):
    if "_cancel_result" in st.session_state:
        ok, msg = st.session_state.pop("_cancel_result")
        st.success(msg) if ok else st.error(msg)

    appts = appointment_service.list_for_patient(user["id"], upcoming_only=False)
    if not appts:
        st.info("You have no appointments yet.")
        return
    for a in appts:
        with panel():
            c1, c2 = st.columns([4, 1])
            with c1:
                st.markdown(
                    f"**Dr. {a['doctor_name']}** — {a['specialty']}  \n"
                    f"{a['date']} at {a['start_time']} {status_badge(a['status'])}"
                    + (f"  \n*{a['reason']}*" if a['reason'] else ""),
                    unsafe_allow_html=True,
                )
            with c2:
                if a["status"] == "booked":
                    if st.button("Cancel", key=f"cancel_{a['id']}"):
                        _confirm_cancel_dialog(user, a)
        st.divider()
