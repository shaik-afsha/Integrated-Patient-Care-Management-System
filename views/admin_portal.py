"""Admin Console — full oversight: analytics, doctor creation, availability,
specialties, pharmacy (full CRUD), prescriptions, health records, all appointments."""
import datetime as dt

import streamlit as st

from core.config import settings
from services import (
    analytics_service, appointment_service, doctor_service,
    health_service, pharmacy_service, prescription_service,
)
from views import medicine_art
from views.components import brand_header, panel, render_html, stat_row, status_badge

DAY_NAMES = doctor_service.DAY_NAMES


def render(user):
    st.sidebar.markdown(f"### {user['full_name']}")
    st.sidebar.caption("Admin")

    page = _sidebar_nav()
    if page == "Log out":
        st.session_state.user = None
        st.rerun()

    if page == "Admin Console":
        _console(user)
    elif page == "Doctors":
        from views.doctors_view import render as render_doctors
        render_doctors(user)
    elif page == "Appointments":
        from views.appointments_view import render as render_appts
        render_appts(user)
    elif page == "SmartCare AI":
        from views.chatbot_view import render as render_chatbot
        render_chatbot(user)


def _sidebar_nav():
    items = ["Admin Console", "Doctors", "Appointments", "SmartCare AI", "Log out"]
    icons = ["🛡️", "➕", "📋", "💬", "↩️"]
    key = "admin_nav"
    if key not in st.session_state:
        st.session_state[key] = "Admin Console"
    for label, icon in zip(items, icons):
        if st.sidebar.button(f"{icon}  {label}", key=f"anav_{label}", width="stretch"):
            st.session_state[key] = label
    return st.session_state[key]


def _console(user):
    with panel():
        brand_header("Admin Console", "Full oversight of PCMS-HS")

    overview = analytics_service.clinic_overview()
    stat_row([
        ("Patients", overview["patients"], "", "👥"),
        ("Doctors", overview["doctors"], "", "🩺"),
        ("Appointments", overview["appointments"], "", "📅"),
        ("Upcoming", overview["upcoming"], "", "⏳"),
    ])

    tabs = st.tabs([
        "Analytics", "Create doctor", "Availability", "Specialties",
        "Pharmacy", "Prescriptions", "Records", "All appointments",
    ])
    with tabs[0]:
        _analytics_tab()
    with tabs[1]:
        _create_doctor_tab()
    with tabs[2]:
        _availability_tab()
    with tabs[3]:
        _specialties_tab()
    with tabs[4]:
        _pharmacy_tab()
    with tabs[5]:
        _prescriptions_tab()
    with tabs[6]:
        _records_tab()
    with tabs[7]:
        _all_appointments_tab()


def _bar_chart(labels, values, orientation="v", color="#4F46E5", height=260):
    import plotly.graph_objects as go
    if orientation == "h":
        fig = go.Figure(go.Bar(
            y=labels, x=values, orientation="h", marker_color=color, marker_line_width=0,
            hovertemplate="%{y}: <b>%{x}</b><extra></extra>",
        ))
        fig.update_layout(xaxis=dict(showgrid=True, gridcolor="#EEF0F6", zeroline=False),
                           yaxis=dict(autorange="reversed"))
    else:
        fig = go.Figure(go.Bar(
            x=labels, y=values, marker_color=color, marker_line_width=0,
            hovertemplate="%{x}: <b>%{y}</b><extra></extra>",
        ))
        fig.update_layout(yaxis=dict(showgrid=True, gridcolor="#EEF0F6", zeroline=False, rangemode="tozero"),
                           xaxis=dict(type="category"))
    fig.update_traces(marker_cornerradius=6, width=0.5 if len(labels) <= 2 else None)
    fig.update_layout(
        margin=dict(t=10, b=10, l=10, r=10), height=height,
        plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)",
        font=dict(family="sans-serif", size=12, color="#334155"),
        bargap=0.55,
        hoverlabel=dict(bgcolor="white", bordercolor="#E2E8F0", font=dict(color="#334155")),
    )
    return fig


def _analytics_tab():
    per_day = analytics_service.appointments_per_day()
    by_status = analytics_service.appointments_by_status()
    by_specialty = analytics_service.appointments_by_specialty()
    busiest = analytics_service.busiest_doctors()
    gaps = analytics_service.staffing_gaps()

    c1, c2 = st.columns(2)
    with c1:
        with panel():
            st.write("**Appointments per day**")
            if per_day:
                fig = _bar_chart([r["date"] for r in per_day], [r["count"] for r in per_day], color="#4F46E5")
                st.plotly_chart(fig, width="stretch")
            else:
                st.caption("No data yet.")
    with c2:
        with panel():
            st.write("**By status**")
            if by_status:
                import plotly.graph_objects as go
                colors = {"booked": "#4F46E5", "completed": "#059669", "cancelled": "#94A3B8", "no_show": "#F59E0B"}
                labels = [r["status"] for r in by_status]
                values = [r["count"] for r in by_status]
                fig = go.Figure(data=[go.Pie(
                    labels=labels, values=values, hole=0.55,
                    marker=dict(colors=[colors.get(s, "#818CF8") for s in labels]),
                    textinfo="percent",
                )])
                fig.update_layout(
                    showlegend=True, margin=dict(t=10, b=10, l=10, r=10), height=260,
                    paper_bgcolor="rgba(0,0,0,0)",
                    legend=dict(orientation="h", yanchor="bottom", y=-0.25),
                )
                st.plotly_chart(fig, width="stretch")
            else:
                st.caption("No data yet.")

    with panel():
        st.write("**Appointments by specialty**")
        if by_specialty:
            fig = _bar_chart([r["specialty"] for r in by_specialty], [r["count"] for r in by_specialty], color="#FB7185")
            st.plotly_chart(fig, width="stretch")
        else:
            st.caption("No data yet.")

    c3, c4 = st.columns(2)
    with c3:
        with panel():
            st.write("**Busiest doctors (upcoming)**")
            if busiest:
                fig = _bar_chart([r["name"] for r in busiest], [r["count"] for r in busiest],
                                  orientation="h", color="#0D9488")
                st.plotly_chart(fig, width="stretch")
            else:
                st.caption("No upcoming appointments yet.")
    with c4:
        with panel():
            st.write("**Staffing gaps**")
            if gaps:
                for g in gaps:
                    st.warning(f"No doctor assigned to **{g}**.")
            else:
                st.success("Every specialty has a doctor with bookable hours.")


def _create_doctor_tab():
    with panel():
        st.caption("Create a login for a new doctor. Only admins can do this.")
        specialties = doctor_service.list_specialties()
        sp_names = [s["name"] for s in specialties]

        if "cd_pw_version" not in st.session_state:
            st.session_state.cd_pw_version = 0
        pw_key = f"cd_password_{st.session_state.cd_pw_version}"

        c1, c2 = st.columns(2)
        with c1:
            full_name = st.text_input("Full name", key="cd_name")
            email = st.text_input("Email", key="cd_email")
            specialty = st.selectbox("Specialty", sp_names, key="cd_specialty") if sp_names else None
            qualification = st.text_input(
                "Qualification", placeholder="e.g. MBBS, MD (Cardiology)", key="cd_qualification",
            )
        with c2:
            pc1, pc2 = st.columns([3, 1])
            with pc1:
                temp_password = st.text_input(
                    "Temporary password", key=pw_key,
                    help="Sent to the doctor by email if you check the box below — never shown again after this.",
                )
            with pc2:
                st.write("")
                st.write("")
                if st.button("🎲 Generate", key="cd_gen_pw", help="Generate a random strong password"):
                    import secrets
                    import string
                    alphabet = string.ascii_letters + string.digits
                    generated = "".join(secrets.choice(alphabet) for _ in range(10)) + "@1"
                    # A NEW widget key each time — Streamlit forbids writing to
                    # session_state[key] once that key's widget has already
                    # rendered THIS run; pre-seeding a not-yet-rendered key
                    # before the rerun is the only safe way to change it.
                    st.session_state.cd_pw_version += 1
                    st.session_state[f"cd_password_{st.session_state.cd_pw_version}"] = generated
                    st.rerun()
            experience = st.number_input("Experience (years)", min_value=0, value=5, key="cd_exp")
            fee = st.number_input("Consultation fee", min_value=0, value=100, key="cd_fee")
            registration_no = st.text_input(
                "Medical registration no.", placeholder="e.g. TNMC 12345", key="cd_regno",
            )

        bio = st.text_area("Short bio", key="cd_bio")

        send_email = st.checkbox(
            "📧 Email login credentials to the doctor after creating the account",
            value=True, key="cd_send_email",
        )
        if send_email and not settings.smtp_configured:
            st.caption(
                "⚠️ SMTP isn't configured yet (SMTP_HOST/SMTP_USERNAME/SMTP_PASSWORD/SMTP_FROM_EMAIL "
                "in .env) — the account will still be created, but the email won't send until that's set up."
            )

        if st.button("Create doctor account", type="primary"):
            if not (full_name and email and temp_password and specialty):
                st.error("Full name, email, temporary password and specialty are required.")
            else:
                specialty_id = next(s["id"] for s in specialties if s["name"] == specialty)
                ok, msg = doctor_service.create_doctor(
                    full_name, email, temp_password, specialty_id, experience, fee, bio,
                    qualification=qualification, registration_no=registration_no,
                )
                if ok:
                    if send_email:
                        from services import email_service
                        sent_ok, sent_msg = email_service.send_doctor_credentials(
                            full_name, email, email, temp_password,
                            specialty=specialty, experience=experience, fee=fee,
                        )
                        if sent_ok:
                            st.success(
                                "Doctor account created successfully. Login credentials "
                                "have been sent to the doctor's email."
                            )
                        else:
                            st.warning(
                                "Doctor account created successfully, but the credential "
                                "email could not be sent. Please check the email/SMTP "
                                "configuration."
                            )
                            st.caption(f"Details: {sent_msg}")
                    else:
                        st.success(msg)
                    # Clear the password field afterward — per the Milestone 4
                    # requirement not to leave a plaintext password sitting
                    # in the Admin UI any longer than necessary.
                    st.session_state.cd_pw_version += 1
                else:
                    st.error(msg)


def _availability_tab():
    with panel():
        doctors = doctor_service.list_doctors()
        if not doctors:
            st.info("Create a doctor first.")
            return
        labels = [f"Dr. {d['name']} ({d['specialty']})" for d in doctors]
        chosen = st.selectbox("Doctor", labels, key="avail_doctor")
        doctor = doctors[labels.index(chosen)]

        slots = doctor_service.get_weekly_slots(doctor["doctor_id"])
        st.write("**Current weekly slots**")
        if slots:
            import pandas as pd
            with panel():
                st.dataframe(pd.DataFrame(slots)[["day", "start", "end"]], width="stretch", hide_index=True)
        else:
            st.caption("No slots configured yet.")

        st.write("**Set a weekly schedule** (same daily slots on the chosen days)")
        days = st.multiselect("Days", DAY_NAMES, default=["Monday", "Wednesday", "Friday"], key="avail_days")
        c1, c2, c3 = st.columns(3)
        with c1:
            day_start = st.time_input("Day start", value=dt.time(9, 0), key="avail_start")
        with c2:
            day_end = st.time_input("Day end", value=dt.time(13, 0), key="avail_end")
        with c3:
            slot_len = st.selectbox("Slot length (min)", [15, 30, 45, 60], index=1, key="avail_len")

        if st.button("Save schedule", type="primary"):
            if not days:
                st.error("Pick at least one day.")
            else:
                ok, msg = doctor_service.set_weekly_schedule(doctor["doctor_id"], days, day_start, day_end, slot_len)
                st.success(msg) if ok else st.error(msg)
                st.rerun()


def _specialties_tab():
    with panel():
        specialties = doctor_service.list_specialties()
        for s in specialties:
            st.markdown(f"{s['icon']} **{s['name']}** — {s['description'] or ''}")

        st.divider()
        st.write("**Add a specialty**")
        c1, c2, c3 = st.columns(3)
        with c1:
            name = st.text_input("Name", key="sp_name")
        with c2:
            desc = st.text_input("Description", key="sp_desc")
        with c3:
            icon = st.text_input("Icon (emoji)", value="🩺", key="sp_icon")
        if st.button("Add specialty"):
            ok, msg = doctor_service.add_specialty(name, desc, icon)
            st.success(msg) if ok else st.error(msg)
            st.rerun()


# ------------------------------------------------------------------ Pharmacy
def _pharmacy_tab():
    medicines = pharmacy_service.list_medicines()
    categories = pharmacy_service.list_categories()

    stat_row([
        ("Medicines", len(medicines), "", "💊"),
        ("Categories", len(categories), "", "🗂️"),
        ("Low stock", pharmacy_service.low_stock_count(), "", "⚠️"),
        ("With photo", sum(1 for m in medicines if m["has_photo"]), "", "📷"),
    ])

    st.markdown("### Medicine catalog")
    filt = st.selectbox("Filter by category", ["All"] + categories, key="ph_filter")
    rows = pharmacy_service.list_medicines(category=filt)

    cols = st.columns(5)
    for i, m in enumerate(rows):
        with cols[i % 5]:
            _medicine_card(m)

    st.divider()
    _add_medicine_form()


def _medicine_card(m):
    with panel():
        medicine_art.render(m, height=110)
        low_stock = " · <span style='color:#D97706;'>Low stock</span>" if m["stock_qty"] <= 10 else ""
        render_html(
            f"""
            <div style="line-height:1.4;">
                <div style="font-weight:700;font-size:0.92rem;">{m['name']}</div>
                <div style="font-weight:700;color:#2563EB;font-size:0.82rem;">{m['category']}</div>
                <div style="color:#64748B;font-size:0.8rem;">{m.get('description') or ''}</div>
                <div style="font-weight:700;margin-top:4px;">₹{m['price']:.0f}{low_stock}</div>
            </div>
            """
        )

        new_qty = st.number_input(
            "Stock", min_value=0, value=m["stock_qty"], key=f"stock_{m['id']}", label_visibility="collapsed",
        )
        cta1, cta2 = st.columns(2)
        with cta1:
            if st.button("Update stock", key=f"stock_update_{m['id']}", width="stretch"):
                pharmacy_service.update_stock(m["id"], new_qty)
                st.rerun()
        with cta2:
            if st.button("🗑 Delete", key=f"delete_{m['id']}", width="stretch"):
                st.session_state[f"confirm_delete_{m['id']}"] = True

        if st.session_state.get(f"confirm_delete_{m['id']}"):
            st.warning(f"Delete **{m['name']}** permanently?")
            dc1, dc2 = st.columns(2)
            with dc1:
                if st.button("Yes, delete", key=f"confirm_yes_{m['id']}", type="primary", width="stretch"):
                    pharmacy_service.delete_medicine(m["id"])
                    st.session_state.pop(f"confirm_delete_{m['id']}", None)
                    st.rerun()
            with dc2:
                if st.button("Cancel", key=f"confirm_no_{m['id']}", width="stretch"):
                    st.session_state.pop(f"confirm_delete_{m['id']}", None)
                    st.rerun()

        with st.expander("📷 Photo"):
            upload = st.file_uploader(
                "Upload (any image format)", type=["png", "jpg", "jpeg", "webp", "gif", "bmp", "tiff"],
                key=f"photo_upload_{m['id']}",
            )
            if upload is not None and st.button("Save photo", key=f"photo_save_{m['id']}"):
                pharmacy_service.set_photo(m["id"], upload.getvalue(), upload.type)
                st.rerun()
            if m["has_photo"] and st.button("Remove photo", key=f"photo_remove_{m['id']}"):
                pharmacy_service.remove_photo(m["id"])
                st.rerun()

        with st.expander("✏️ Edit details"):
            e_name = st.text_input("Name", value=m["name"], key=f"edit_name_{m['id']}")
            e_category = st.text_input("Category", value=m["category"], key=f"edit_cat_{m['id']}")
            e_strength = st.text_input("Strength", value=m.get("strength", ""), key=f"edit_strength_{m['id']}")
            e_form = st.selectbox(
                "Form", pharmacy_service.FORM_CHOICES,
                index=pharmacy_service.FORM_CHOICES.index(m.get("form") or "tablet")
                if (m.get("form") or "tablet") in pharmacy_service.FORM_CHOICES else 0,
                key=f"edit_form_{m['id']}",
            )
            e_price = st.number_input("Price (₹)", min_value=0.0, value=float(m["price"]), key=f"edit_price_{m['id']}")
            e_desc = st.text_area("Description", value=m.get("description") or "", key=f"edit_desc_{m['id']}")
            if st.button("Save changes", key=f"edit_save_{m['id']}", type="primary"):
                pharmacy_service.update_medicine(
                    m["id"], name=e_name, category_name=e_category, description=e_desc,
                    price=e_price, strength=e_strength, form=e_form,
                )
                st.success("Updated.")
                st.rerun()


def _add_medicine_form():
    st.markdown("### Add a medicine")
    with panel():
        c1, c2, c3 = st.columns(3)
        with c1:
            name = st.text_input("Name", key="med_name")
        with c2:
            strength = st.text_input("Strength", value="500 mg", key="med_strength")
        with c3:
            form = st.selectbox("Form", pharmacy_service.FORM_CHOICES, key="med_form")

        c4, c5, c6 = st.columns(3)
        with c4:
            category = st.text_input("Category", value="General", key="med_category")
        with c5:
            price = st.number_input("Price (₹)", min_value=0.0, value=50.0, key="med_price")
        with c6:
            qty = st.number_input("Stock", min_value=0, value=100, key="med_qty")

        desc = st.text_input("Description", key="med_desc")
        upload = st.file_uploader(
            "Medicine photo (optional, any image format)",
            type=["png", "jpg", "jpeg", "webp", "gif", "bmp", "tiff"], key="med_photo",
        )
        st.caption("No photo? A clean illustration for the chosen form is used instead.")

        if st.button("Add to catalog", type="primary"):
            if not name:
                st.error("Name is required.")
            else:
                photo_bytes = upload.getvalue() if upload is not None else None
                photo_mime = upload.type if upload is not None else None
                ok, msg = pharmacy_service.add_medicine(
                    name, category, desc, price, qty, strength=strength, form=form,
                    photo_bytes=photo_bytes, photo_mime=photo_mime,
                )
                st.success(msg) if ok else st.error(msg)
                st.rerun()


def _prescriptions_tab():
    with panel():
        st.caption("Every prescription — who prescribed what, to whom.")
        status = st.selectbox("Status", ["All", "active", "refilled", "expired", "cancelled"], key="rx_status_filter")
        rows = prescription_service.list_all(status=status)
        st.caption(f"{len(rows)} medicine line(s)")
        if rows:
            import pandas as pd
            df = pd.DataFrame(rows)
            st.dataframe(df, width="stretch", hide_index=True)
        else:
            st.info("No prescriptions yet.")


def _records_tab():
    with panel():
        st.caption("Add a vitals record for a patient (feeds the heart dashboard & analytics).")
        from core.database import session_scope
        from models.models import User

        with session_scope() as s:
            patients = [(u.id, u.full_name) for u in s.query(User).filter(User.role == "patient").all()]

        if not patients:
            st.info("No patients registered yet.")
            return

        labels = [p[1] for p in patients]
        chosen = st.selectbox("Patient", labels, key="rec_patient")
        patient_id = patients[labels.index(chosen)][0]

        c1, c2, c3 = st.columns(3)
        with c1:
            bp = st.text_input("Blood pressure", "120/80", key="rec_bp")
            hr = st.number_input("Heart rate", min_value=0, value=75, key="rec_hr")
        with c2:
            spo2 = st.number_input("SpO2 %", min_value=0, max_value=100, value=98, key="rec_spo2")
            ef = st.number_input("Ejection fraction %", min_value=0, max_value=100, value=60, key="rec_ef")
        with c3:
            co = st.number_input("Cardiac output", min_value=0.0, value=5.5, step=0.1, key="rec_co")
            trop = st.number_input("Troponin", min_value=0.0, value=0.02, step=0.01, format="%.3f", key="rec_trop")

        diagnosis = st.text_input("Diagnosis", key="rec_diag")
        ecg_note = st.text_input("ECG note", key="rec_ecg")

        if st.button("Save record", type="primary"):
            ok, msg = health_service.add_record(
                patient_id, None, bp, hr, spo2, ef, co, trop, diagnosis, ecg_note,
            )
            st.success(msg) if ok else st.error(msg)


def _all_appointments_tab():
    with panel():
        view = st.radio("View", ["Table", "Calendar"], horizontal=True, key="all_appt_view")
        specialties = doctor_service.list_specialties()
        c1, c2 = st.columns(2)
        with c1:
            sp_name = st.selectbox("Specialty", ["All"] + [s["name"] for s in specialties], key="all_appt_sp")
        with c2:
            status = st.selectbox("Status", ["All", "booked", "completed", "cancelled", "no_show"], key="all_appt_status")

        specialty_id = next((s["id"] for s in specialties if s["name"] == sp_name), None) if sp_name != "All" else None
        rows = appointment_service.list_all(specialty_id=specialty_id, status=status)
        st.caption(f"{len(rows)} appointment(s)")

        if view == "Table":
            import pandas as pd
            if rows:
                st.dataframe(pd.DataFrame(rows)[["date", "start_time", "patient_name", "doctor_name", "specialty", "status", "source"]],
                             width="stretch", hide_index=True)
            else:
                st.info("No appointments match this filter.")
        else:
            import datetime as dt
            from views.components import calendar_grid, calendar_nav, month_calendar

            mode = st.selectbox("View", ["Day", "Week", "Month"], index=1, key="admin_cal_mode")
            ref_date = calendar_nav("admin_cal_offset", mode)

            events = [
                {
                    "date": dt.date.fromisoformat(a["date"]),
                    "start_time": dt.datetime.strptime(a["start_time"], "%H:%M").time(),
                    "status": a["status"],
                    "label": f"{a['patient_name']} · Dr. {a['doctor_name']}",
                }
                for a in rows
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
