"""PCMS-HS — Streamlit entry point. Run with:  streamlit run app.py"""
import logging

import streamlit as st

from core.config import settings
from views.components import load_theme

# ---------------- Audit log for the SmartCare AI tool-call trace ----------------
# (see ai/smartcare_agent.py — every tool_start/tool_end line comes through here)
_audit_log = logging.getLogger("smartcare")
if not _audit_log.handlers:
    _handler = logging.StreamHandler()
    _handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s | %(message)s"))
    _audit_log.addHandler(_handler)
_audit_log.setLevel(logging.INFO)
_audit_log.propagate = False

# ---------------- Page config ----------------
st.set_page_config(page_title="PCMS-HS", page_icon="🩺", layout="wide")

load_theme()

# ---------------- Session defaults ----------------
if "user" not in st.session_state:
    st.session_state.user = None

# ---------------- Routing ----------------
if st.session_state.user is None:
    from views.auth_view import render as render_auth
    render_auth()
else:
    user = st.session_state.user
    role = user["role"]

    if role == "admin":
        from views.admin_portal import render as render_admin
        render_admin(user)
    elif role == "doctor":
        from views.doctor_portal import render as render_doctor
        render_doctor(user)
    else:
        from views.patient_dashboard import render as render_patient
        render_patient(user)
