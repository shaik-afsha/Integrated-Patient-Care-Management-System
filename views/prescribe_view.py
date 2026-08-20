"""E-Prescription — the doctor's dedicated prescription-writing page. As the
doctor fills in the form, a live preview (styled like the actual PDF report)
updates alongside it — Streamlit reruns the script on every widget change, so
the preview is naturally always in sync with no extra plumbing needed.

Medicine selection is a dropdown pulled from the real pharmacy catalog (never
free text), and the doctor's specialty is read-only / predefined from their
own profile — matching the Milestone 3 requirement that fixed information
like specialization isn't something the doctor re-types each time.

Form-reset note: Streamlit forbids writing to a widget's session_state key
after that widget has already been instantiated on the same run (it raises
StreamlitAPIException). So instead of resetting `st.session_state.rx_advice`
etc. directly after "Issue prescription", every field that needs to clear
uses a *versioned* key (`f"rx_advice_{version}"`) — bumping the version
number after a successful issue gives every text field a brand-new,
empty-by-default widget instance on the next run. That's the only reliable
way to clear a widget's value in Streamlit without touching its state.
"""
import datetime as dt

import streamlit as st

from services import appointment_service, pharmacy_service, prescription_service
from views import medicine_art
from views.components import brand_header, panel, render_html, status_badge


def render(doctor, user):
    with panel():
        brand_header("E-Prescription", "Prescribe medicines and issue a report")

    tab_new, tab_latest = st.tabs(["New prescription", "Latest prescriptions"])
    with tab_new:
        _new_prescription(doctor)
    with tab_latest:
        _latest(doctor)


def _form_version() -> int:
    if "rx_form_version" not in st.session_state:
        st.session_state.rx_form_version = 0
    return st.session_state.rx_form_version


def _new_prescription(doctor):
    meds = pharmacy_service.list_medicines()
    if not meds:
        st.info("No medicines in the catalog yet — ask an admin to add some in Pharmacy.")
        return

    if "rx_items" not in st.session_state:
        st.session_state.rx_items = []

    v = _form_version()

    st.markdown("**Most used medications**")
    quick_cols = st.columns(5)
    for i, m in enumerate(meds[:5]):
        with quick_cols[i % 5]:
            with panel():
                medicine_art.render(m, height=80)
                _medicine_summary_html(m)

    st.divider()

    appts = appointment_service.list_for_doctor(doctor["doctor_id"])
    patient_names = sorted({a["patient_name"] for a in appts}) or ["(no patients yet)"]

    left, right = st.columns([1, 1])

    with left:
        c1, c2 = st.columns(2)
        with c1:
            patient_name = st.selectbox("Patient", patient_names, key="rx_patient")
        with c2:
            diagnosis = st.text_input("Diagnosis", key=f"rx_diagnosis_{v}")

        appt_patient = next((a for a in appts if a["patient_name"] == patient_name), None)

        st.markdown("### Add medication")
        med_labels = [f"{m['name']} · {m['category']}" for m in meds]
        with panel():
            mc1, mc2, mc3 = st.columns(3)
            with mc1:
                med_choice = st.selectbox("Medicine", med_labels, key="rx_med")
                dosage = st.text_input("Dosage", "1 tablet", key="rx_dosage")
            with mc2:
                frequency = st.text_input("Frequency", "Twice a day", key="rx_freq")
                duration = st.text_input("Duration", "7 days", key="rx_duration")
            with mc3:
                qty = st.number_input("Qty", min_value=1, value=14, key="rx_qty")
                instructions = st.text_input("Instructions", "After food", key="rx_instructions")

            if st.button("+ Add to prescription", type="primary", key="rx_add_item"):
                med = meds[med_labels.index(med_choice)]
                st.session_state.rx_items.append({
                    "medicine_id": med["id"], "name": med["name"], "form": med.get("form", ""),
                    "dosage": dosage, "frequency": frequency, "duration": duration,
                    "qty": int(qty), "instructions": instructions,
                })
                st.rerun()

        if st.session_state.rx_items:
            st.write("**Items in this prescription:**")
            for idx, it in enumerate(st.session_state.rx_items):
                ic1, ic2 = st.columns([5, 1])
                with ic1:
                    st.write(f"- {it['name']} · {it['dosage']} · {it['frequency']} · "
                             f"{it['duration']} · qty {it['qty']}")
                with ic2:
                    if st.button("✕", key=f"rx_remove_{idx}"):
                        st.session_state.rx_items.pop(idx)
                        st.rerun()

        advice = st.text_area(
            "Advice / notes", placeholder="Diet, follow-up, warnings... (one per line)",
            key=f"rx_advice_{v}",
        )

        if st.button("✅ Issue prescription", type="primary", key="rx_issue"):
            if not appt_patient:
                st.error("Select a valid patient (they must have visited you before).")
            elif not st.session_state.rx_items:
                st.error("Add at least one medication first.")
            else:
                ok, msg = prescription_service.create_prescription(
                    doctor["doctor_id"], appt_patient["patient_id"], diagnosis,
                    st.session_state.rx_items, advice=advice,
                )
                if ok:
                    st.success(msg)
                    st.session_state.rx_items = []
                    st.session_state.rx_form_version = v + 1  # gives diagnosis/advice a fresh, empty widget
                    st.rerun()
                else:
                    st.error(msg)

    with right:
        st.markdown("**Live preview**")
        patient_id = appt_patient["patient_id"] if appt_patient else None
        _preview(doctor, patient_name, patient_id, diagnosis, st.session_state.rx_items, advice)


def _medicine_summary_html(m):
    """Compact, centered medicine summary used on the quick-reference cards —
    one markdown block instead of several stacked st.caption() calls, which
    is what was causing the large vertical gaps between lines (each
    st.caption/st.markdown call gets its own default block spacing)."""
    low_stock = " · <span style='color:#D97706;'>Low stock</span>" if m["stock_qty"] <= 10 else ""
    render_html(
        f"""
        <div style="text-align:center;line-height:1.35;">
            <div style="font-weight:700;font-size:0.92rem;color:#0F172A;">{m['name']}</div>
            <div style="font-weight:700;color:#2563EB;font-size:0.78rem;margin-top:1px;">{m['category']}</div>
            <div style="color:#64748B;font-size:0.75rem;">{m.get('description') or ''}</div>
            <div style="font-weight:700;margin-top:2px;">₹{m['price']:.0f}</div>
            <div style="color:#64748B;font-size:0.75rem;">In stock: {m['stock_qty']}{low_stock}</div>
        </div>
        """
    )


def _preview_photo_cell(medicine_id, name, form):
    """A tiny inline thumbnail for the live preview table — real photo if the
    medicine has one, otherwise a simple emoji placeholder (the full SVG
    placeholder is overkill at this size)."""
    if medicine_id:
        data, mime = pharmacy_service.medicine_photo_bytes(medicine_id)
        if data:
            import base64
            import html as _html
            b64 = base64.b64encode(data).decode("ascii")
            alt = _html.escape(f"Photo of {name}")
            return (f'<img src="data:{mime};base64,{b64}" alt="{alt}" '
                    f'style="width:32px;height:32px;object-fit:contain;border-radius:6px;background:#F8FAFC;" />')
    icon = {"syrup": "🧪", "cream": "🧴", "injection": "💉", "drops": "💧"}.get((form or "").lower(), "💊")
    return f'<span style="font-size:20px;">{icon}</span>'


def _preview(doctor, patient_name, patient_id, diagnosis, items, advice):
    """A read-only, styled approximation of the PDF — pure HTML/CSS inside a
    panel, rebuilt from current form state on every rerun. Mirrors
    report_service.py's layout section-for-section so what the doctor sees
    here is what actually gets generated."""
    today = dt.date.today().strftime("%d %b %Y")
    valid_until = (dt.date.today() + dt.timedelta(days=30)).strftime("%d %b %Y")
    rx_no_placeholder = "(assigned on issue)"

    snap = prescription_service.patient_snapshot(patient_id) if patient_id else {
        "gender": "", "phone": "", "bp": "", "pulse": "",
    }

    rows_html = "".join(
        f"<tr><td style='text-align:center;'>{_preview_photo_cell(it.get('medicine_id'), it['name'], it.get('form',''))}</td>"
        f"<td><b>{it['name']}</b><br>"
        f"<span style='color:#64748B;font-size:11px'>{it.get('form','')}</span></td>"
        f"<td>{it['dosage']}</td><td>{it['frequency']}</td><td>{it['duration']}</td>"
        f"<td>{it['qty']}</td><td>{it['instructions']}</td></tr>"
        for it in items
    ) or "<tr><td colspan='7' style='color:#94A3B8;text-align:center;'>No medications added yet</td></tr>"

    advice_html = ""
    if advice and advice.strip():
        lines = [ln.strip("-• ").strip() for ln in advice.splitlines() if ln.strip()]
        advice_html = "".join(f"<li>{ln}</li>" for ln in lines)
        advice_html = f"<ul style='margin:4px 0 0 18px;padding:0;'>{advice_html}</ul>"

    vitals_html = ""
    if snap["bp"] or snap["pulse"]:
        cells = "".join(
            f"<div style='text-align:center;'><div style='color:#64748B;font-size:10px;'>{lbl}</div>"
            f"<div style='font-weight:700;'>{val}</div></div>"
            for lbl, val in (("BP", snap["bp"]), ("Pulse", snap["pulse"])) if val
        )
        vitals_html = f"<div style='display:flex;gap:16px;'>{cells}</div>"

    with panel():
        html = (
            f"""
            <div style="border:1px solid #E2E8F0;border-radius:12px;padding:18px;background:white;">
                <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:10px;">
                    <div style="display:flex;align-items:center;gap:10px;">
                        <div style="width:38px;height:38px;border-radius:10px;background:#2563EB;
                                    display:flex;align-items:center;justify-content:center;
                                    color:white;font-weight:800;font-size:1.3rem;">+</div>
                        <div>
                            <div style="font-size:1.25rem;font-weight:800;color:#2563EB;line-height:1.1;">PCMS-HS</div>
                            <div style="font-size:0.72rem;color:#64748B;">Integrated Patient Care · Heart &amp; Multi-Specialty Clinic</div>
                        </div>
                    </div>
                    <div style="background:#2563EB;color:white;border-radius:8px;padding:8px 14px;text-align:center;min-width:120px;">
                        <div style="font-weight:800;font-size:0.85rem;letter-spacing:0.5px;">PRESCRIPTION</div>
                        <div style="font-size:0.7rem;margin-top:4px;opacity:0.9;">{rx_no_placeholder}</div>
                    </div>
                </div>
                <hr style="border:none;border-top:2px solid #E2E8F0;margin:12px 0;">
                <div style="background:#EFF6FF;border:1px solid #E2E8F0;border-radius:8px;
                            padding:10px 14px;display:flex;justify-content:space-between;font-size:13px;gap:10px;">
                    <div>
                        <div style="color:#2563EB;font-size:10px;font-weight:700;">DOCTOR DETAILS</div>
                        <div><b>Dr. {doctor['name']}</b></div>
                        {f'<div style="font-size:11px;color:#334155;">{doctor["qualification"]}</div>' if doctor.get('qualification') else ''}
                        <div style="font-weight:700;color:#2563EB;">{doctor['specialty']}</div>
                    </div>
                    <div>
                        <div style="color:#2563EB;font-size:10px;font-weight:700;">PATIENT DETAILS</div>
                        <div>Name: <b>{patient_name}</b></div>
                        <div>Gender: {snap['gender'] or '—'}</div>
                    </div>
                    <div style="text-align:right;">
                        <div style="color:#64748B;font-size:10px;">Date: {today}</div>
                        <div style="color:#64748B;font-size:10px;">Valid until:</div>
                        <div style="font-weight:700;color:#2563EB;">{valid_until}</div>
                    </div>
                </div>
                <div style="margin:10px 0;background:#EFF6FF;border:1px solid #BFDBFE;border-radius:8px;
                            padding:10px 14px;display:flex;justify-content:space-between;align-items:center;gap:10px;">
                    <div>
                        <div style="font-weight:700;color:#0F172A;font-size:0.8rem;">Diagnosis</div>
                        <div style="font-size:0.95rem;">{diagnosis or 'Not specified'}</div>
                    </div>
                    {vitals_html}
                </div>
                <div style="font-size:1.2rem;color:#2563EB;font-weight:800;font-style:italic;display:inline;">Rx</div>
                <span style="font-weight:700;color:#2563EB;font-size:0.85rem;margin-left:8px;">PRESCRIBED MEDICINES</span>
                <table style="width:100%;border-collapse:collapse;font-size:12px;margin-top:6px;">
                    <thead>
                        <tr style="background:#2563EB;color:white;">
                            <th style="padding:6px;text-align:center;">Photo</th>
                            <th style="padding:6px;text-align:left;">Medication</th>
                            <th style="padding:6px;text-align:left;">Dosage</th>
                            <th style="padding:6px;text-align:left;">Frequency</th>
                            <th style="padding:6px;text-align:left;">Duration</th>
                            <th style="padding:6px;text-align:left;">Qty</th>
                            <th style="padding:6px;text-align:left;">Instructions</th>
                        </tr>
                    </thead>
                    <tbody>{rows_html}</tbody>
                </table>
                <div style="display:flex;justify-content:space-between;gap:16px;margin-top:12px;">
                    <div style="font-size:12px;flex:2;"><b style="color:#2563EB;">Advice</b>{advice_html or '<br>—'}</div>
                    <div style="font-size:12px;flex:1;background:#EFF6FF;border:1px solid #E2E8F0;border-radius:8px;padding:8px 12px;">
                        <div style="color:#64748B;font-size:10px;">NEXT FOLLOW-UP</div>
                        <div style="font-weight:700;">{valid_until}</div>
                        <div style="color:#64748B;font-size:10px;">(or as advised)</div>
                    </div>
                </div>
                <div style="margin-top:24px;text-align:right;font-size:12px;">
                    ______________________<br>
                    <b>Dr. {doctor['name']}</b><br>
                    {doctor['specialty']} · Signature &amp; Seal
                </div>
            </div>
            """
        )
        render_html(html)


def _latest(doctor):
    rows = prescription_service.list_for_doctor(doctor["doctor_id"])
    st.caption(f"{len(rows)} prescription(s)")
    if not rows:
        st.info("No prescriptions yet.")
        return

    for r in rows:
        with panel():
            st.markdown(
                f"**{r['rx_code']}** · {r['date']} · {r['patient']} · {r['medicines']} "
                f"{status_badge(r['status'])}",
                unsafe_allow_html=True,
            )
            from views.pharmacy_view import _prescription_actions
            _prescription_actions(r, key_prefix="doc_latest")

    st.divider()
    st.markdown("**Update a prescription's status**")
    labels = [f"{r['rx_code']} · {r['patient']}" for r in rows]
    chosen = st.selectbox("Prescription", labels, key="rx_status_select")
    new_status = st.selectbox("Set status", ["active", "refilled", "expired", "cancelled"], key="rx_status_set")
    if st.button("Apply", key="rx_status_apply"):
        rx = rows[labels.index(chosen)]
        ok, msg = prescription_service.update_status(rx["id"], new_status)
        st.success(msg) if ok else st.error(msg)
        st.rerun()
