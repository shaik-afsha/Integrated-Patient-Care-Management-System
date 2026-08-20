"""Browse doctors — used by the Patient and Admin sidebars alike."""
import streamlit as st

from services import doctor_service
from views.components import brand_header, panel


def render(user=None):
    with panel():
        brand_header("Doctors", "Browse specialists, fees and clinic hours")

    specialties = doctor_service.list_specialties()
    names = ["All specialties"] + [s["name"] for s in specialties]

    with panel():
        c1, c2, c3 = st.columns(3)
        with c1:
            chosen = st.selectbox("Specialty", names, key="doc_browse_specialty")
        with c2:
            search = st.text_input("Search by name", key="doc_browse_search", placeholder="e.g. Iyer")
        with c3:
            sort = st.selectbox(
                "Sort by", ["Fee: low to high", "Fee: high to low", "Most experienced"],
                key="doc_browse_sort",
            )

    sort_key = {"Fee: low to high": "fee_asc", "Fee: high to low": "fee_desc",
                "Most experienced": "experience"}[sort]

    specialty_id = None
    if chosen != "All specialties":
        specialty_id = next(s["id"] for s in specialties if s["name"] == chosen)

    doctors = doctor_service.list_doctors(specialty_id=specialty_id, search=search or None, sort=sort_key)
    st.caption(f"{len(doctors)} doctor(s)")

    cols = st.columns(3)
    for i, d in enumerate(doctors):
        with cols[i % 3]:
            with panel():
                hours = doctor_service.schedule_summary(d["doctor_id"])
                hours_line = f"🕐 {hours}\n\n" if hours else "🕐 *No weekly hours set yet*\n\n"
                st.markdown(
                    f"**{d['specialty_icon']} ₹{d['fee']:.0f}**  \n"
                    f"### Dr. {d['name']}\n"
                    f"<span style='color:#7C3AED;font-weight:600'>{d['specialty']}</span>  \n"
                    f"{d['experience_years']} yrs experience\n\n"
                    f"{hours_line}"
                    f"{d['bio'] or ''}",
                    unsafe_allow_html=True,
                )
            st.write("")
