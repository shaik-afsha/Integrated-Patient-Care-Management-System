"""Renders a medicine's image everywhere it appears (Pharmacy, E-Prescription
cards, admin catalog): a real uploaded photo if one exists, otherwise a clean,
themed SVG illustration keyed off the medicine's *form* (tablet/capsule/syrup/
cream/injection/drops/...) so the catalog never shows an empty box.
"""
import base64

import streamlit as st

_FORM_STYLE = {
    "tablet":    {"bg": "#EFF6FF", "fg": "#2563EB", "icon": "\U0001F48A"},   # 💊
    "capsule":   {"bg": "#F0FDFA", "fg": "#0D9488", "icon": "\U0001F48A"},
    "syrup":     {"bg": "#FEF3C7", "fg": "#D97706", "icon": "\U0001F9EA"},   # 🧪
    "cream":     {"bg": "#FCE7F3", "fg": "#DB2777", "icon": "\U0001FAA7"},   # 🪧-ish / tube
    "injection": {"bg": "#EEF2FF", "fg": "#4338CA", "icon": "\U0001F489"},   # 💉
    "drops":     {"bg": "#ECFEFF", "fg": "#0891B2", "icon": "\U0001F4A7"},   # 💧
    "inhaler":   {"bg": "#F0FDF4", "fg": "#16A34A", "icon": "\U0001FEC1"},   # 🫁
    "other":     {"bg": "#F1F5F9", "fg": "#475569", "icon": "\U0001F48A"},
}


def _style_for(form: str) -> dict:
    return _FORM_STYLE.get((form or "tablet").lower(), _FORM_STYLE["tablet"])


def placeholder_svg(name: str, form: str, size: int = 160) -> str:
    """A clean, colour-coded card — no external image needed."""
    style = _style_for(form)
    initials = "".join(w[0] for w in (name or "?").split()[:2]).upper() or "Rx"
    return f"""
    <svg width="100%" height="{size}" viewBox="0 0 200 160" xmlns="http://www.w3.org/2000/svg">
        <rect x="0" y="0" width="200" height="160" rx="14" fill="{style['bg']}"/>
        <circle cx="100" cy="62" r="34" fill="white" opacity="0.7"/>
        <text x="100" y="75" font-size="34" text-anchor="middle">{style['icon']}</text>
        <text x="100" y="120" font-size="15" font-weight="700" text-anchor="middle" fill="{style['fg']}">{initials}</text>
        <text x="100" y="140" font-size="10" text-anchor="middle" fill="{style['fg']}" opacity="0.75">{(form or 'tablet').title()}</text>
    </svg>
    """


def render(medicine: dict, height: int = 150):
    """medicine: dict from pharmacy_service (has 'id', 'has_photo', 'name', 'form').
    Renders a real photo if one was uploaded, else the SVG placeholder."""
    if medicine.get("has_photo"):
        from services import pharmacy_service
        data, mime = pharmacy_service.medicine_photo_bytes(medicine["id"])
        if data:
            b64 = base64.b64encode(data).decode("ascii")
            import html as _html
            alt = _html.escape(f"Photo of {medicine.get('name', 'medicine')}")
            st.markdown(
                f'<img src="data:{mime};base64,{b64}" alt="{alt}" '
                f'style="width:100%;height:{height}px;object-fit:contain;'
                f'border-radius:12px;background:#F8FAFC;" />',
                unsafe_allow_html=True,
            )
            return
    st.markdown(placeholder_svg(medicine.get("name", ""), medicine.get("form", "tablet"), height),
                unsafe_allow_html=True)
