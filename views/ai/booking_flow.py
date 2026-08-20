"""The booking wizard — the ONLY code path that writes an appointment from
the chat surface. Deliberately NOT an LLM tool: a dropdown built from
get_available_slots() can only ever contain a real, currently-free time, so
the model cannot invent a slot that doesn't exist. The single write
(appointment_service.book_appointment) only runs after an explicit
"Confirm booking" click, and it re-checks the slot is still free at that
moment (someone else may have taken it while this patient was choosing).
"""
import datetime as dt

import streamlit as st

from services import appointment_service, doctor_service


def render(user):
    """Renders the guided booking widgets. Call this from chatbot_view.py
    when signals["start_booking"] is True."""
    with st.container(border=True):
        head_col, close_col = st.columns([6, 1])
        with head_col:
            st.markdown("**📅 Guided booking**")
        with close_col:
            if st.button("✕", key="wiz_close", help="Close"):
                st.session_state.pop("show_booking_wizard", None)
                st.rerun()

        specialties = doctor_service.list_specialties()
        spec_names = [s["name"] for s in specialties]
        if not spec_names:
            st.info("No specialties configured yet — ask an admin to add one.")
            return

        c1, c2 = st.columns(2)
        with c1:
            specialty = st.selectbox("Specialty", spec_names, key="wiz_specialty")
        specialty_id = next(s["id"] for s in specialties if s["name"] == specialty)

        doctors = doctor_service.list_doctors(specialty_id=specialty_id)
        if not doctors:
            st.warning(f"No doctors currently assigned to {specialty}.")
            return

        with c2:
            doc_labels = [f"Dr. {d['name']} — ₹{d['fee']:.0f} · {d['experience_years']}y" for d in doctors]
            chosen_label = st.selectbox("Doctor", doc_labels, key="wiz_doctor")
        doctor = doctors[doc_labels.index(chosen_label)]

        c3, c4 = st.columns(2)
        with c3:
            on_date = st.date_input(
                "Date", value=dt.date.today(), min_value=dt.date.today(),
                max_value=dt.date.today() + dt.timedelta(days=60), key="wiz_date",
            )
        with c4:
            reason = st.text_input("Reason for visit", key="wiz_reason", placeholder="e.g. persistent cough")

        slots = appointment_service.get_available_slots(doctor["doctor_id"], on_date)
        if not slots:
            st.info(f"Dr. {doctor['name']} has no free slots on {on_date.isoformat()}. Try another date.")
            return

        slot = st.radio("Available times", slots, key="wiz_slot", horizontal=True)

        if st.button("✅ Confirm booking", key="wiz_confirm", type="primary"):
            # Re-check freshness right before writing — the whole reason this
            # is a deterministic step and not something the LLM decided.
            fresh_slots = appointment_service.get_available_slots(doctor["doctor_id"], on_date)
            if slot not in fresh_slots:
                st.error("Sorry — that slot was just taken. Please pick another.")
                return
            ok, msg = appointment_service.book_appointment(
                user["id"], doctor["doctor_id"], on_date, slot, reason=reason, source="chatbot",
            )
            if ok:
                st.success(msg)
                st.session_state.pop("show_booking_wizard", None)
                st.balloons()
            else:
                st.error(msg)
