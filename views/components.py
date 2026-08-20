"""Small reusable Streamlit UI building blocks shared by every dashboard."""
from pathlib import Path

import streamlit as st

_STYLES_PATH = Path(__file__).resolve().parent.parent / "assets" / "styles.css"


def load_theme():
    css = _STYLES_PATH.read_text()
    st.markdown(f"<style>{css}</style>", unsafe_allow_html=True)


def brand_header(title="PCMS-HS", subtitle="Patient Care Management System - Healthcare Services"):
    st.markdown(
        f"""
        <div style="display:flex;align-items:center;gap:10px;margin-bottom:4px;">
            <span style="font-size:1.8rem;">🩺</span>
            <span class="ipcms-brand-title">{title}</span>
        </div>
        <div class="ipcms-brand-sub">{subtitle}</div>
        """,
        unsafe_allow_html=True,
    )


_VARIANT_CYCLE = ["primary", "coral", "teal", "dark"]


def stat_card(label, value, variant="", icon=""):
    """variant: 'primary' (indigo/violet), 'coral' (rose/amber),
    'teal' (teal/cyan), 'dark' (deep indigo). Empty defaults to 'primary'."""
    cls = f"ipcms-card {variant or 'primary'}".strip()
    st.markdown(
        f"""
        <div class="{cls}">
            <div class="label">{icon}  {label}</div>
            <div class="value">{value}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def stat_row(items):
    """items: list of (label, value, variant, icon) tuples, rendered as columns.
    If variant is falsy, colors auto-rotate through the theme's 4 hues."""
    cols = st.columns(len(items))
    for i, (col, (label, value, variant, icon)) in enumerate(zip(cols, items)):
        with col:
            stat_card(label, value, variant or _VARIANT_CYCLE[i % len(_VARIANT_CYCLE)], icon)


def status_badge(status: str) -> str:
    status = (status or "").lower()
    return f'<span class="ipcms-badge {status}">{status.replace("_", " ").title()}</span>'


from contextlib import contextmanager


_panel_counter = {"n": 0}


def render_html(html: str):
    """st.markdown(..., unsafe_allow_html=True) for multi-line HTML built
    from an indented Python f-string.

    Strips each line's leading/trailing whitespace before rendering. Without
    this, a conditional block that evaluates to an empty string (e.g.
    `{f'<div>...</div>' if x else ''}` sitting alone on its own line) leaves
    a line containing only the Python source's indentation whitespace —
    which Markdown's CommonMark parser treats as a blank line, ending the
    current block. Every indented HTML line that follows then gets parsed
    as a NEW indented code block (4+ leading spaces = code block, per the
    CommonMark spec) instead of as HTML, so the rest of the card renders as
    literal escaped source code in the UI instead of the actual layout.
    This is a subtle, very easy trap to hit with any multi-line f-string
    HTML snippet — use this helper instead of a bare st.markdown(...,
    unsafe_allow_html=True) for anything with more than one line."""
    st.markdown("\n".join(line.strip() for line in html.splitlines()), unsafe_allow_html=True)


@contextmanager
def panel():
    """A real bordered card that content can go INSIDE (unlike raw HTML divs,
    which Streamlit renders as empty siblings, not actual wrappers).

    Every call gets a unique key prefixed "ipcms_panel_" — Streamlit
    guarantees a container given `key=` renders with CSS class
    `st-key-<key>`, which is the officially documented, version-stable way
    to target a specific container's styling (internal data-testids have
    changed across Streamlit releases, so we don't rely on those anymore).

    Usage:  with panel(): st.write(...)"""
    _panel_counter["n"] += 1
    key = f"ipcms_panel_{_panel_counter['n']}"
    with st.container(border=True, key=key):
        yield


def vitals_ring(vitals):
    """Renders the mentor-style 'heart in the middle, vitals around it' panel.
    Pure decorative HTML (no interactive widgets needed inside), so a plain
    st.markdown block is fine here — unlike panel(), which needs real widgets."""
    def cell(icon, label, value):
        return (
            f'<div class="ipcms-vring-cell">'
            f'<div class="ipcms-vring-icon">{icon}</div>'
            f'<div class="ipcms-vring-label">{label}</div>'
            f'<div class="ipcms-vring-value">{value}</div>'
            f'</div>'
        )

    bp = vitals.get("blood_pressure") or "—"
    hr = f"{vitals['heart_rate']} bpm" if vitals.get("heart_rate") is not None else "—"
    spo2 = f"{vitals['pulse_oximetry']}%" if vitals.get("pulse_oximetry") is not None else "—"
    ef = f"{vitals['ejection_fraction']}%" if vitals.get("ejection_fraction") is not None else "—"
    trop = f"{vitals['troponin']} ng/mL" if vitals.get("troponin") is not None else "—"
    co = f"{vitals['cardiac_output']} L/min" if vitals.get("cardiac_output") is not None else "—"
    ecg = vitals.get("ecg_note") or "—"

    st.markdown(
        f"""
        <div class="ipcms-vring-title">LIVE VITALS</div>
        <div class="ipcms-vring-grid">
            {cell("🩸", "Blood Pressure", bp)}
            {cell("💧", "Cardiac Output", co)}
            {cell("🧪", "Troponin", trop)}
            <div class="ipcms-vring-heart">
                <div class="ipcms-vring-heart-icon">🫀</div>
                <div class="ipcms-vring-heart-value">{hr}</div>
                <div class="ipcms-vring-heart-label">Heart Rate</div>
            </div>
            {cell("🫁", "Pulse Oximetry", spo2)}
            {cell("📈", "Ejection Fraction", ef)}
            {cell("〰️", "ECG / EKG", ecg)}
        </div>
        """,
        unsafe_allow_html=True,
    )


def sidebar_nav(items, key_prefix="nav"):
    """items: list of (label, icon) tuples. Returns the selected label.
    Renders as a vertical set of buttons styled like the mentor's sidebar nav,
    remembering the current selection in session_state."""
    state_key = f"{key_prefix}_selected"
    if state_key not in st.session_state:
        st.session_state[state_key] = items[0][0]

    for label, icon in items:
        if st.sidebar.button(f"{icon}  {label}", key=f"{key_prefix}_{label}"):
            st.session_state[state_key] = label

    return st.session_state[state_key]


_CAL_COLORS = {
    "booked": "#4F46E5",     # indigo
    "completed": "#059669",  # emerald
    "cancelled": "#94A3B8",  # slate (muted, de-emphasized)
    "no_show": "#F59E0B",    # amber
}


def calendar_grid(events, days, start_hour=8, end_hour=18, title_key="label"):
    """Renders an hourly grid for whatever list of dates you pass in — one
    column per date. Used for both Day view (pass 1 date) and Week view
    (pass 7 consecutive dates)."""
    import datetime as dt

    today = dt.date.today()
    by_slot = {}
    for e in events:
        if e["date"] not in days:
            continue
        hour = e["start_time"].hour
        by_slot.setdefault((e["date"], hour), []).append(e)

    ncols = len(days)
    header_cells = "".join(
        f'<div class="ipcms-cal-headcell {"today" if d == today else ""}">'
        f'<div class="dow">{d.strftime("%a").upper()}</div>'
        f'<div class="dom">{d.strftime("%d %b")}</div></div>'
        for d in days
    )

    rows_html = ""
    for hour in range(start_hour, end_hour):
        label = dt.time(hour, 0).strftime("%I %p").lstrip("0")
        cells = ""
        for d in days:
            items = by_slot.get((d, hour), [])
            blocks = ""
            for e in items:
                color = _CAL_COLORS.get(e.get("status", "booked"), "#4F46E5")
                text = e.get(title_key, "")
                time_str = e["start_time"].strftime("%H:%M")
                blocks += (
                    f'<div class="ipcms-cal-block" style="background:{color};">'
                    f'{time_str} {text}</div>'
                )
            cells += f'<div class="ipcms-cal-cell">{blocks}</div>'
        rows_html += f'<div class="ipcms-cal-timelabel">{label}</div>{cells}'

    st.markdown(
        f"""
        <div class="ipcms-cal-wrap">
            <div class="ipcms-cal-grid" style="grid-template-columns:64px repeat({ncols}, 1fr);">
                <div></div>{header_cells}
            </div>
            <div class="ipcms-cal-grid ipcms-cal-body" style="grid-template-columns:64px repeat({ncols}, 1fr);">
                {rows_html}
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def week_calendar(events, week_start, start_hour=8, end_hour=18, title_key="label"):
    """Convenience wrapper: renders the Mon-Sun week starting at week_start."""
    import datetime as dt
    days = [week_start + dt.timedelta(days=i) for i in range(7)]
    calendar_grid(events, days, start_hour, end_hour, title_key)


def month_calendar(events, year, month, title_key="label"):
    """Traditional month grid — each day cell shows a count badge and up to
    2 event labels (a month is too dense to show full time-slots legibly)."""
    import calendar as cal_mod
    import datetime as dt

    today = dt.date.today()
    by_day = {}
    for e in events:
        by_day.setdefault(e["date"], []).append(e)

    weeks = cal_mod.Calendar(firstweekday=0).monthdatescalendar(year, month)
    header = "".join(
        f'<div class="ipcms-cal-headcell"><div class="dow">{d}</div></div>'
        for d in ["MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"]
    )

    rows_html = ""
    for week in weeks:
        row_cells = ""
        for d in week:
            items = by_day.get(d, [])
            dim = " ipcms-cal-dim" if d.month != month else ""
            today_cls = " today" if d == today else ""
            badges = "".join(
                f'<div class="ipcms-cal-block" style="background:{_CAL_COLORS.get(e.get("status","booked"), "#4F46E5")};">'
                f'{e["start_time"].strftime("%H:%M")} {e.get(title_key,"")}</div>'
                for e in items[:2]
            )
            more = f'<div class="ipcms-cal-more">+{len(items)-2} more</div>' if len(items) > 2 else ""
            row_cells += (
                f'<div class="ipcms-cal-monthcell{dim}{today_cls}">'
                f'<div class="ipcms-cal-monthdate">{d.day}</div>{badges}{more}</div>'
            )
        rows_html += f'<div class="ipcms-cal-monthrow">{row_cells}</div>'

    st.markdown(
        f"""
        <div class="ipcms-cal-wrap">
            <div class="ipcms-cal-grid" style="grid-template-columns:repeat(7, 1fr);">{header}</div>
            {rows_html}
        </div>
        """,
        unsafe_allow_html=True,
    )


def calendar_nav(state_key, mode):
    """Renders ◀ / Today / ▶ controls and returns the reference date to
    display around, based on the offset stored in session_state[state_key]."""
    import datetime as dt

    if state_key not in st.session_state:
        st.session_state[state_key] = 0

    c1, c2, c3, c4 = st.columns([1, 1, 1, 5])
    with c1:
        if st.button("◀", key=f"{state_key}_prev"):
            st.session_state[state_key] -= 1
    with c2:
        if st.button("Today", key=f"{state_key}_today"):
            st.session_state[state_key] = 0
    with c3:
        if st.button("▶", key=f"{state_key}_next"):
            st.session_state[state_key] += 1

    today = dt.date.today()
    offset = st.session_state[state_key]
    if mode == "Day":
        return today + dt.timedelta(days=offset)
    elif mode == "Month":
        year = today.year + (today.month - 1 + offset) // 12
        month = (today.month - 1 + offset) % 12 + 1
        return dt.date(year, month, 1)
    else:  # Week
        return today - dt.timedelta(days=today.weekday()) + dt.timedelta(weeks=offset)
