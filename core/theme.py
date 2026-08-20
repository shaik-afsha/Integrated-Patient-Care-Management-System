"""PCMS-HS design tokens — the single source of truth for every color used
in Python-generated HTML/CSS snippets (email templates, OCR result cards,
PDF-adjacent HTML, prescription previews, etc.).

These values are a deliberate 1:1 mirror of assets/styles.css's :root
custom properties ("Clinical Blue" theme) — Streamlit's own widget chrome
reads the CSS variables directly, while everything this app builds as raw
HTML strings (st.markdown(unsafe_allow_html=True) snippets, email HTML,
which can't reference a page's CSS custom properties since it renders in
a completely separate document/email client) needs the literal hex values
in Python instead. Keeping one file as the source for the Python side, and
one block of :root variables as the source for the CSS side, with the
values kept in sync between them, is what actually prevents the ~170
scattered, drifting hardcoded colors flagged in the Phase 1 audit —
splitting one shared token set in two files (rather than one) is not
duplication for its own sake: CSS custom properties and raw emailable/
exportable HTML genuinely cannot share a single file, so this is the
minimum necessary duplication, not scope creep.

Usage: `from core.theme import COLORS` then `COLORS.primary`, etc. — never
type a new hex literal directly in a view/service file; add it here first
if a genuinely new color is needed, so the next person doesn't have to
guess whether it was intentional or a one-off copy-paste.
"""
from types import SimpleNamespace

COLORS = SimpleNamespace(
    bg="#F4F6F9",
    surface="#FFFFFF",

    primary="#2563EB",        # blue-600
    primary_dark="#1D4ED8",   # blue-700
    primary_light="#60A5FA",  # blue-400

    teal="#0D9488",           # teal-600
    slate="#334155",          # slate-700

    sidebar_from="#0B2545",   # deep navy
    sidebar_to="#123A63",     # rich navy-blue

    danger="#DC2626",
    danger_bg="#FEE2E2",
    danger_border="#FECACA",
    danger_text="#B91C1C",

    warning="#D97706",
    warning_bg="#FEF3C7",
    warning_border="#FDE68A",
    warning_text="#92400E",
    warning_text_dark="#78350F",  # deeper amber — safety-note body text vs. its heading

    success="#059669",
    success_bg="#D1FAE5",
    success_text="#047857",

    info_bg="#EFF6FF",
    info_border="#BFDBFE",
    info_text="#1D4ED8",
    info_text_dark="#1E3A5F",

    text="#0F172A",
    text_muted="#64748B",
    text_faint="#94A3B8",
    text_body="#475569",       # slate-600 — body copy, between text and text_muted
    on_primary_muted="#DBEAFE",  # pale blue text/labels on a dark primary background
    border="#E2E8F0",
    surface_muted="#F8FAFC",
)
