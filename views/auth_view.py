"""Login / Register screen. Registration ALWAYS creates a patient — there is
no role selector on this form, by design (see services/auth_service.py)."""
import streamlit as st

from services import auth_service
from views.components import brand_header, panel


def render():
    left, mid, right = st.columns([1, 1.4, 1])
    with mid:
        st.write("")  # small top spacer
        with panel():
            brand_header()
            st.write(
                "Book care, track vitals, and ask SmartCare AI — "
                "all in one place."
            )

            tab_login, tab_register = st.tabs(["Log in", "Register"])

            with tab_login:
                _login_form()

            with tab_register:
                _register_form()


def _login_form():
    email = st.text_input("Email", key="login_email", placeholder="you@example.com")
    password = st.text_input(
        "Password", type="password", key="login_password", placeholder="Your password"
    )

    if st.button("Log in", key="login_btn", width="stretch"):
        if not email or not password:
            st.error("Please enter both email and password.")
            return
        user, lockout_msg = auth_service.login_user(email, password)
        if user:
            st.session_state.user = user
            st.rerun()
        elif lockout_msg:
            st.error(lockout_msg)
        else:
            st.error("Invalid email or password.")

    st.caption("Doctor accounts are created by an administrator — patients register below.")


def _register_form():
    st.caption(
        "Password must be 8+ characters with an uppercase letter, "
        "a number, and a special character."
    )

    full_name = st.text_input("Full name", key="reg_name")
    email = st.text_input("Email", key="reg_email")

    c1, c2 = st.columns(2)
    with c1:
        gender = st.selectbox("Gender", ["Male", "Female", "Other"], key="reg_gender")
    with c2:
        phone = st.text_input("Phone", key="reg_phone")

    password = st.text_input("Password", type="password", key="reg_password")
    confirm_password = st.text_input(
        "Confirm password", type="password", key="reg_confirm"
    )

    if st.button("Create account", key="reg_btn", width="stretch"):
        if password != confirm_password:
            st.error("Passwords do not match.")
            return

        ok, message = auth_service.register_user(
            full_name, email, gender, phone, password
        )
        if ok:
            st.success(message + " Switch to the Log in tab to continue.")
        else:
            st.error(message)
