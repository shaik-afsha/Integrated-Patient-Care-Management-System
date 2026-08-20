"""Pharmacy — read-only for Patient and Doctor (all Create/Update/Delete lives
in views/admin_portal.py, gated to the admin role only). Patients see their
own prescriptions plus the full catalog with search, category filter, a
medicine detail view and a simple session-based cart. Doctors only get the
catalog browse (no prescriptions-of-mine, no cart — they issue prescriptions
from views/prescribe_view.py instead)."""
import streamlit as st

from services import pharmacy_service, prescription_service, report_service
from views import medicine_art
from views.components import brand_header, panel, render_html, status_badge


def _cart():
    if "cart" not in st.session_state:
        st.session_state.cart = {}  # medicine_id -> qty
    return st.session_state.cart


def render(user):
    is_patient = user.get("role") == "patient"

    with panel():
        brand_header("Pharmacy", "Available medicines and your prescriptions" if is_patient
                     else "Available medicines (read-only)")

    if st.session_state.get("pharmacy_selected_medicine"):
        _medicine_detail(user, st.session_state["pharmacy_selected_medicine"])
        return

    if is_patient:
        tab_rx, tab_browse = st.tabs(["My prescriptions", "Browse pharmacy"])
        with tab_rx:
            _my_prescriptions(user)
        with tab_browse:
            _browse(user)
    else:
        _browse(user)


def _prescription_actions(rx, key_prefix):
    """View (inline preview) / Download / Share row for a prescription's PDF.
    Share can't attach the actual PDF (mailto:/wa.me links can't carry file
    attachments — no browser API allows that from a web page), so it shares
    a plain-text summary instead and says so, rather than pretending to
    attach a file it can't."""
    if not report_service.reportlab_available():
        return
    full = prescription_service.get_full(rx["id"])
    if not full:
        return
    pdf_bytes = report_service.safe_generate(full)
    if not pdf_bytes:
        return

    c1, c2, c3 = st.columns(3)
    with c1:
        view_key = f"{key_prefix}_view_{rx['id']}"
        if st.button("👁 View", key=view_key, width="stretch"):
            st.session_state[f"{key_prefix}_showpdf_{rx['id']}"] = not st.session_state.get(
                f"{key_prefix}_showpdf_{rx['id']}", False
            )
    with c2:
        st.download_button(
            "📄 Download", data=pdf_bytes, file_name=f"{rx['rx_code']}.pdf",
            mime="application/pdf", key=f"{key_prefix}_dl_{rx['id']}", width="stretch",
        )
    with c3:
        with st.popover("🔗 Share", width="stretch"):
            _share_links(full)

    if st.session_state.get(f"{key_prefix}_showpdf_{rx['id']}"):
        import base64
        b64 = base64.b64encode(pdf_bytes).decode("ascii")
        st.markdown(
            f'<iframe src="data:application/pdf;base64,{b64}" '
            f'width="100%" height="480" style="border:1px solid #E2E8F0;border-radius:8px;"></iframe>',
            unsafe_allow_html=True,
        )
        st.caption("If the preview doesn't render in your browser, use Download instead.")


def _share_links(full):
    """Text-only share links — mailto: and WhatsApp deep links, since neither
    can carry a real file attachment from a web page. The PDF itself still
    needs to be downloaded and attached manually. `full` is always the dict
    from prescription_service.get_full() (consistent keys regardless of
    which list view called us), never the caller's own row shape."""
    import urllib.parse

    doctor_name = full.get("doctor_name") or ""
    summary = (
        f"Prescription {full.get('rx_code', '')}"
        + (f" from Dr. {doctor_name}" if doctor_name else "")
        + f" ({full.get('date', '')}) — {full.get('diagnosis') or 'see attached'}."
    )
    subject = urllib.parse.quote(f"Prescription {full.get('rx_code', '')}")
    body = urllib.parse.quote(summary)
    st.markdown(f"[📧 Email]({f'mailto:?subject={subject}&body={body}'})")
    st.markdown(f"[💬 WhatsApp](https://wa.me/?text={body})")
    st.caption("These share a text summary only — download the PDF first if you want to attach the actual file.")


# ------------------------------------------------------------ My prescriptions
def _my_prescriptions(user):
    rows = prescription_service.list_for_patient(user["id"])
    active = sum(1 for r in rows if r["status"] == "active")
    st.caption(f"{len(rows)} prescription(s) · {active} active")

    if not rows:
        st.info("No prescriptions on file yet.")
        return

    for rx in rows:
        with panel():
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

            _prescription_actions(rx, key_prefix="pharmacy")


def _item_photo(item):
    """Real medicine photo if the medicine has one, else the same themed
    placeholder used everywhere else in the Pharmacy."""
    med_id = item.get("medicine_id")
    if med_id:
        data, mime = pharmacy_service.medicine_photo_bytes(med_id)
        if data:
            import base64
            b64 = base64.b64encode(data).decode("ascii")
            import html as _html
            alt = _html.escape(f"Photo of {item.get('medicine') or 'medicine'}")
            st.markdown(
                f'<img src="data:{mime};base64,{b64}" alt="{alt}" '
                f'style="width:100%;height:100px;object-fit:contain;'
                f'border-radius:10px;background:#F8FAFC;" />',
                unsafe_allow_html=True,
            )
            return
    st.markdown(medicine_art.placeholder_svg(item.get("medicine", ""), item.get("form", "tablet"), 100),
                unsafe_allow_html=True)


def _prescription_card_html(rx):
    """A letterhead-style header mirroring the PDF layout: bold, colour-
    highlighted, centered Specialty and Diagnosis instead of small plain
    left-aligned text — matches the format requested for the downloadable
    report."""
    specialty = rx.get("specialty") or ""
    diagnosis = rx.get("diagnosis") or "Not specified"
    render_html(
        f"""
        <div style="border:1px solid #E2E8F0;border-radius:10px;padding:14px 16px;
                    background:#FFFFFF;margin-bottom:10px;">
            <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;">
                <div>
                    <div style="font-weight:700;font-size:1.05rem;color:#0F172A;">Dr. {rx['doctor']}</div>
                    <div style="text-align:center;font-weight:700;color:#2563EB;font-size:0.95rem;margin-top:2px;">
                        {specialty}
                    </div>
                </div>
                <div style="text-align:right;font-size:0.8rem;color:#64748B;">
                    📅 {rx['date']} · {rx['rx_code']}<br>valid till {rx.get('valid_until') or '—'}
                </div>
            </div>
            <div style="margin-top:10px;background:#EFF6FF;border:1px solid #BFDBFE;border-radius:8px;
                        padding:8px 12px;text-align:center;font-weight:700;color:#2563EB;font-size:1rem;">
                Diagnosis: {diagnosis}
            </div>
        </div>
        """
    )
    st.markdown(status_badge(rx["status"]), unsafe_allow_html=True)


# ------------------------------------------------------------------ Browse
def _browse(user):
    is_patient = user.get("role") == "patient"

    with panel():
        c1, c2 = st.columns(2)
        with c1:
            categories = ["All"] + pharmacy_service.list_categories()
            category = st.selectbox("Category", categories, key="pharmacy_category")
        with c2:
            search = st.text_input("Search medicine", placeholder="e.g. Atorvastatin", key="pharmacy_search")

    medicines = pharmacy_service.list_medicines(category=category, search=search or None)
    st.caption(f"{len(medicines)} medicine(s) available")

    cart = _cart() if is_patient else None
    cols = st.columns(4)
    for i, m in enumerate(medicines):
        with cols[i % 4]:
            with panel():
                medicine_art.render(m, height=120)
                if st.button(m["name"], key=f"med_open_{m['id']}", width="stretch"):
                    st.session_state["pharmacy_selected_medicine"] = m["id"]
                    st.rerun()
                low_stock = " · <span style='color:#D97706;'>⚠️ Low stock</span>" if m["stock_qty"] <= 10 else ""
                st.markdown(
                    f"""
                    <div style="line-height:1.4;">
                        <div style="font-weight:700;color:#2563EB;font-size:0.85rem;">{m['category']}</div>
                        <div style="color:#64748B;font-size:0.82rem;">{m.get('description') or ''}</div>
                        <div style="font-weight:700;margin-top:4px;">₹{m['price']:.0f}</div>
                        <div style="color:#64748B;font-size:0.82rem;">In stock: {m['stock_qty']}{low_stock}</div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
                if is_patient:
                    disabled = m["stock_qty"] <= 0
                    if st.button("🛒 Add to cart", key=f"cart_add_{m['id']}",
                                 width="stretch", disabled=disabled):
                        cart[m["id"]] = cart.get(m["id"], 0) + 1
                        st.toast(f"Added {m['name']} to cart")

    if is_patient and cart:
        with st.expander(f"🛒 Cart ({sum(cart.values())} item(s))", expanded=False):
            for med_id, qty in list(cart.items()):
                med = pharmacy_service.get_medicine(med_id)
                if not med:
                    continue
                cc1, cc2, cc3 = st.columns([3, 1, 1])
                with cc1:
                    st.write(f"{med['name']} — ₹{med['price']:.0f} each")
                with cc2:
                    st.write(f"x{qty}")
                with cc3:
                    if st.button("Remove", key=f"cart_remove_{med_id}"):
                        cart.pop(med_id, None)
                        st.rerun()
            total = sum(
                (pharmacy_service.get_medicine(mid) or {"price": 0})["price"] * qty
                for mid, qty in cart.items()
            )
            st.markdown(f"**Estimated total: ₹{total:.0f}**")
            st.caption(
                "Ordering and payment aren't part of this release — this cart is a "
                "preview of what a future checkout flow will use."
            )


# --------------------------------------------------------------- Detail page
def _medicine_detail(user, medicine_id):
    med = pharmacy_service.get_medicine(medicine_id)
    if not med:
        st.session_state.pop("pharmacy_selected_medicine", None)
        st.error("That medicine is no longer available.")
        return

    if st.button("← Back to Pharmacy"):
        st.session_state.pop("pharmacy_selected_medicine", None)
        st.rerun()

    with panel():
        c1, c2 = st.columns([1, 2])
        with c1:
            medicine_art.render(med, height=220)
        with c2:
            st.markdown(f"## {med['name']}")
            if med.get("strength"):
                st.caption(med["strength"])
            low_stock = " · <span style='color:#D97706;'>⚠️ Low stock</span>" if med["stock_qty"] <= 10 else ""
            st.markdown(
                f"""
                <div style="line-height:1.7;font-size:0.95rem;">
                    <div><b>Category:</b> <span style="color:#2563EB;font-weight:700;">{med['category']}</span></div>
                    <div><b>Form:</b> {(med.get('form') or 'tablet').title()}</div>
                    <div><b>Use:</b> {med.get('description') or '—'}</div>
                    <div><b>Price:</b> ₹{med['price']:.0f}</div>
                    <div><b>Availability:</b> {med['stock_qty']} in stock{low_stock}</div>
                </div>
                """,
                unsafe_allow_html=True,
            )

            if user.get("role") == "patient":
                cart = _cart()
                qty = st.number_input("Quantity", min_value=1, max_value=max(1, med["stock_qty"]),
                                       value=1, key=f"detail_qty_{medicine_id}")
                if st.button("🛒 Add to cart", type="primary", disabled=med["stock_qty"] <= 0):
                    cart[medicine_id] = cart.get(medicine_id, 0) + int(qty)
                    st.success(f"Added {qty} × {med['name']} to your cart.")
