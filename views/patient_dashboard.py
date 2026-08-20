"""Patient Dashboard — vitals overview + sidebar routing to Appointments,
Doctors, Pharmacy, My Reports, SmartCare AI."""
import streamlit as st

from services import appointment_service, health_service
from views.components import brand_header, panel, render_html, stat_row, vitals_ring


def render(user):
    st.sidebar.markdown(f"### {user['full_name']}")
    st.sidebar.caption("Patient")

    page = _sidebar_nav()

    if page == "Logout":
        st.session_state.user = None
        st.rerun()

    if page == "My Health":
        _my_health(user)
    elif page == "Appointments":
        from views.appointments_view import render as render_appts
        render_appts(user)
    elif page == "Doctors":
        from views.doctors_view import render as render_doctors
        render_doctors(user)
    elif page == "Pharmacy":
        from views.pharmacy_view import render as render_pharmacy
        render_pharmacy(user)
    elif page == "My Reports":
        from views.reports_view import render as render_reports
        render_reports(user)
    elif page == "SmartCare AI":
        from views.chatbot_view import render as render_chatbot
        render_chatbot(user)


def _sidebar_nav():
    items = ["My Health", "Appointments", "Doctors", "Pharmacy", "My Reports", "SmartCare AI", "Logout"]
    icons = ["💜", "📅", "🩺", "💊", "📄", "💬", "↩️"]
    key = "patient_nav"
    if key not in st.session_state:
        st.session_state[key] = "My Health"
    for label, icon in zip(items, icons):
        if st.sidebar.button(f"{icon}  {label}", key=f"pnav_{label}", width="stretch"):
            st.session_state[key] = label
    return st.session_state[key]


def _my_health(user):
    vitals = health_service.latest_vitals(user["id"])
    upcoming = appointment_service.list_for_patient(user["id"], upcoming_only=True)

    with panel():
        brand_header(f"Welcome, {user['full_name'].split()[0]}!", "Your heart-health overview")

    col_left, col_right = st.columns([2, 1])

    with col_left:
        with panel():
            if not vitals:
                st.markdown("**LIVE VITALS**")
                st.info("No vitals recorded yet. Your doctor will add these after your visit.")
            else:
                vitals_ring(vitals)

    with col_right:
        with panel():
            st.markdown("**Next appointment**")
            if upcoming:
                nxt = upcoming[0]
                st.markdown(f"**Dr. {nxt['doctor_name']}**  \n{nxt['specialty']}  \n{nxt['date']} at {nxt['start_time']}")
                if len(upcoming) > 1:
                    st.caption(f"+{len(upcoming) - 1} more upcoming")
            else:
                st.caption("No upcoming appointments.")
            st.markdown("---")
            st.markdown("**Last diagnosis**")
            st.write(vitals["diagnosis"] if vitals and vitals.get("diagnosis") else "—")

    st.write("")
    st.markdown("### How you're tracking")
    history = health_service.history(user["id"])
    if len(history) >= 2:
        import pandas as pd
        import plotly.graph_objects as go
        df = pd.DataFrame(history)
        with panel():
            metric = st.selectbox(
                "Chart", ["heart_rate", "ejection_fraction", "pulse_oximetry", "troponin", "cardiac_output"],
                key="vitals_chart_metric",
            )
            chart_df = df[["recorded_at", metric]].dropna()
            chart_df["recorded_at"] = chart_df["recorded_at"].str[:10]
            fig = go.Figure(go.Scatter(
                x=chart_df["recorded_at"], y=chart_df[metric], mode="lines+markers",
                line=dict(color="#4F46E5", width=3), marker=dict(size=8, color="#4F46E5"),
                fill="tozeroy", fillcolor="rgba(79,70,229,0.08)",
            ))
            fig.update_layout(
                margin=dict(t=10, b=10, l=10, r=10), height=280,
                plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)",
                font=dict(family="sans-serif", size=12, color="#334155"),
                yaxis=dict(showgrid=True, gridcolor="#EEF0F6", zeroline=False),
                xaxis=dict(type="category"),
            )
            st.plotly_chart(fig, width="stretch")
    else:
        with panel():
            st.caption("Not enough recorded vitals yet to chart a trend.")

    st.write("")
    st.markdown("### My prescriptions")
    from services import prescription_service
    rx_rows = prescription_service.list_for_patient(user["id"])
    if not rx_rows:
        st.caption("No prescriptions on file yet.")
    else:
        from views.pharmacy_view import _item_photo, _prescription_actions, _prescription_card_html
        for rx in rx_rows:
            with st.expander(f"{rx['rx_code']} · {rx['date']} · Dr. {rx['doctor']} · {rx['diagnosis'] or ''}"):
                _prescription_card_html(rx)
                cols = st.columns(min(len(rx["items"]), 3) or 1)
                for i, item in enumerate(rx["items"]):
                    with cols[i % len(cols)]:
                        with panel():
                            _item_photo(item)
                            render_html(
                                f"""
                                <div style="line-height:1.4;">
                                    <div style="font-weight:700;">{item['medicine']}</div>
                                    <div style="color:#64748B;font-size:0.82rem;">{item['dosage']} · {item['frequency']}</div>
                                    <div style="color:#64748B;font-size:0.82rem;">{item['duration']} · qty {item.get('qty', 0)}</div>
                                    {f'<div style="color:#64748B;font-size:0.82rem;">{item["instructions"]}</div>' if item.get('instructions') else ''}
                                </div>
                                """
                            )
                if rx.get("advice"):
                    st.markdown(f"**Advice:** {rx['advice']}")
                _prescription_actions(rx, key_prefix="dash")
