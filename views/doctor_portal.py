"""Doctor Portal — schedule, appointments, analytics, patient conditions,
plus E-Prescription and read-only Pharmacy as separate sidebar pages."""
import datetime as dt

import streamlit as st

from services import appointment_service, doctor_service, prescription_service
from views.components import brand_header, panel, stat_row, status_badge


def render(user):
    st.sidebar.markdown(f"### {user['full_name']}")
    st.sidebar.caption("Doctor")

    page = _sidebar_nav()
    if page == "Logout":
        st.session_state.user = None
        st.rerun()

    doctor = doctor_service.get_doctor_by_user(user["id"])
    if not doctor:
        st.error("No doctor profile is linked to this account. Contact the admin.")
        return

    if page == "Doctor Portal":
        _portal(doctor)
    elif page == "E-Prescription":
        from views.prescribe_view import render as render_prescribe
        render_prescribe(doctor, user)
    elif page == "Pharmacy":
        from views.pharmacy_view import render as render_pharmacy
        render_pharmacy(user)
    elif page == "Doctors":
        from views.doctors_view import render as render_doctors
        render_doctors(user)
    elif page == "SmartCare AI":
        from views.chatbot_view import render as render_chatbot
        render_chatbot(user)


def _sidebar_nav():
    items = ["Doctor Portal", "E-Prescription", "Pharmacy", "Doctors", "SmartCare AI", "Logout"]
    icons = ["🩺", "📝", "💊", "👥", "💬", "↩️"]
    key = "doctor_nav"
    if key not in st.session_state:
        st.session_state[key] = "Doctor Portal"
    for label, icon in zip(items, icons):
        if st.sidebar.button(f"{icon}  {label}", key=f"dnav_{label}", width="stretch"):
            st.session_state[key] = label
    return st.session_state[key]


def _portal(doctor):
    with panel():
        brand_header(
            f"Dr. {doctor['name']}",
            f"{doctor['specialty']} · {doctor['experience_years']} yrs experience · ₹{doctor['fee']:.0f} per consultation",
        )

    today_appts = appointment_service.list_for_doctor(doctor["doctor_id"], on_date=dt.date.today())
    all_appts = appointment_service.list_for_doctor(doctor["doctor_id"])
    completed = [a for a in all_appts if a["status"] == "completed"]
    upcoming = [a for a in all_appts if a["status"] == "booked" and a["date"] >= dt.date.today().isoformat()]
    unique_patients = len({a["patient_id"] for a in all_appts})

    stat_row([
        ("Today", len(today_appts), "", "📆"),
        ("Upcoming", len(upcoming), "", "⏳"),
        ("Completed", len(completed), "", "✅"),
        ("Unique patients", unique_patients, "", "❤️"),
    ])

    tab_schedule, tab_appts, tab_analytics, tab_conditions = st.tabs(
        ["Schedule", "Appointments", "Analytics", "Patient conditions"]
    )

    with tab_schedule:
        _schedule_tab(doctor)
    with tab_appts:
        _appointments_tab(doctor)
    with tab_analytics:
        _analytics_tab(all_appts)
    with tab_conditions:
        _patient_conditions_tab(all_appts)


def _schedule_tab(doctor):
    import datetime as dt
    from views.components import calendar_grid, calendar_nav, month_calendar

    mode = st.selectbox("View", ["Day", "Week", "Month"], index=1, key="doc_cal_mode")
    ref_date = calendar_nav("doc_cal_offset", mode)

    appts = appointment_service.list_for_doctor(doctor["doctor_id"])
    events = [
        {
            "date": dt.date.fromisoformat(a["date"]),
            "start_time": dt.datetime.strptime(a["start_time"], "%H:%M").time(),
            "status": a["status"],
            "label": a["patient_name"],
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

    with st.expander("Weekly availability (recurring hours set by admin)"):
        slots = doctor_service.get_weekly_slots(doctor["doctor_id"])
        if slots:
            import pandas as pd
            with panel():
                st.dataframe(pd.DataFrame(slots)[["day", "start", "end"]], width="stretch", hide_index=True)
        else:
            st.info("No weekly availability set yet. Ask the admin to configure your schedule.")


def _appointments_tab(doctor):
    sub = st.radio("View", ["Today", "Upcoming", "History"], horizontal=True, key="doc_appt_sub")
    all_appts = appointment_service.list_for_doctor(doctor["doctor_id"])
    today = dt.date.today().isoformat()

    if sub == "Today":
        rows = [a for a in all_appts if a["date"] == today]
    elif sub == "Upcoming":
        rows = [a for a in all_appts if a["date"] >= today and a["status"] == "booked"]
    else:
        rows = [a for a in all_appts if a["status"] in ("completed", "no_show", "cancelled")]

    if not rows:
        st.info("Nothing here.")
        return

    for a in rows:
        c1, c2, c3 = st.columns([3, 1, 1])
        with c1:
            st.markdown(
                f"**{a['patient_name']}**  \n{a['date']} at {a['start_time']}"
                + (f" · {a['reason']}" if a['reason'] else ""),
            )
            st.markdown(status_badge(a["status"]), unsafe_allow_html=True)
        if a["status"] == "booked":
            with c2:
                if st.button("✅ Done", key=f"done_{a['id']}"):
                    appointment_service.mark_status(a["id"], "completed", requesting_doctor_id=doctor["doctor_id"])
                    st.rerun()
            with c3:
                if st.button("🚫 No-show", key=f"noshow_{a['id']}"):
                    appointment_service.mark_status(a["id"], "no_show", requesting_doctor_id=doctor["doctor_id"])
                    st.rerun()
        st.divider()


def _analytics_tab(all_appts):
    from views.components import panel
    if not all_appts:
        with panel():
            st.info("No appointment data yet.")
        return
    import datetime as dt
    from collections import Counter

    import plotly.graph_objects as go

    counts = Counter(a["status"] for a in all_appts)
    colors = {"booked": "#4F46E5", "completed": "#059669", "cancelled": "#94A3B8", "no_show": "#F59E0B"}

    c1, c2 = st.columns(2)

    with c1:
        with panel():
            st.write("**Appointments trend** (last 14 days)")
            since = dt.date.today() - dt.timedelta(days=13)
            by_day = Counter(
                a["date"] for a in all_appts
                if dt.date.fromisoformat(a["date"]) >= since
            )
            days = [(since + dt.timedelta(days=i)).isoformat() for i in range(14)]
            fig = go.Figure(go.Scatter(
                x=days, y=[by_day.get(d, 0) for d in days],
                mode="lines+markers",
                line=dict(color="#2563EB", width=3),
                marker=dict(size=7, color="#2563EB"),
                fill="tozeroy", fillcolor="rgba(37,99,235,0.08)",
            ))
            fig.update_layout(
                margin=dict(t=10, b=10, l=10, r=10), height=280,
                plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)",
                yaxis=dict(showgrid=True, gridcolor="#EEF0F6"),
                xaxis=dict(tickangle=-45),
            )
            st.plotly_chart(fig, width="stretch")

    with c2:
        with panel():
            st.write("**Appointments by status**")
            fig = go.Figure(data=[go.Pie(
                labels=list(counts.keys()), values=list(counts.values()), hole=0.55,
                marker=dict(colors=[colors.get(s, "#818CF8") for s in counts.keys()]),
                textinfo="percent",
            )])
            fig.update_layout(
                showlegend=True, margin=dict(t=10, b=10, l=10, r=10), height=280,
                paper_bgcolor="rgba(0,0,0,0)",
                legend=dict(orientation="h", yanchor="bottom", y=-0.2),
            )
            st.plotly_chart(fig, width="stretch")

    with panel():
        st.write("**Appointments by day of week**")
        weekday_names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
        by_weekday = Counter(
            weekday_names[dt.date.fromisoformat(a["date"]).weekday()] for a in all_appts
        )
        fig = go.Figure(go.Bar(
            x=weekday_names, y=[by_weekday.get(d, 0) for d in weekday_names],
            marker_color="#0D9488", marker_line_width=0,
        ))
        fig.update_layout(
            margin=dict(t=10, b=10, l=10, r=10), height=260,
            plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)",
            yaxis=dict(showgrid=True, gridcolor="#EEF0F6"),
        )
        st.plotly_chart(fig, width="stretch")


def _patient_conditions_tab(all_appts):
    st.caption(f"{len({a['patient_id'] for a in all_appts})} patient(s) have seen you.")
    search = st.text_input("Search patients", key="doc_patient_search")

    seen = {}
    for a in all_appts:
        seen.setdefault(a["patient_name"], []).append(a["date"])

    for name, dates in sorted(seen.items()):
        if search and search.lower() not in name.lower():
            continue
        st.markdown(f"👤 **{name}** · {len(dates)} visit(s) · last {max(dates)}")
