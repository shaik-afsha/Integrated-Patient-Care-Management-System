"""Generate a downloadable, professional PDF prescription — styled after a
real hospital prescription letterhead: a heart+cross clinic badge, a
"PRESCRIPTION" tag with a decorative (non-scanning) barcode pattern, boxed
Doctor / Patient / Date panels, a diagnosis banner with a small vitals strip,
a medicine table with photos, bulleted advice + a follow-up box, and a
signed-and-sealed footer.

Doctor/Patient boxes are deliberately minimal — Doctor: name + specialty.
Patient: name + gender. No qualification, registration number, age, or
phone on the document; those aren't tracked as prescription-relevant fields
here and were explicitly left out to keep the report simple and accurate to
only what the system actually knows with confidence.

Two constraints baked into every design choice below:
1. reportlab's built-in fonts (Helvetica etc.) do NOT render emoji or most
   Unicode symbol glyphs — they'd show as blank boxes. So every "icon" here
   is a drawn reportlab shape (circles, bars) or plain text, never emoji.
   The Streamlit live preview (HTML, browser-rendered) can use real emoji.
2. reportlab is imported lazily so the rest of the app keeps working
   perfectly on a machine where it isn't installed yet — safe_generate()
   just returns None and the UI shows a friendly message instead of
   crashing.
"""
import logging

log = logging.getLogger("smartcare.report")

CLINIC_NAME = "PCMS-HS"
CLINIC_TAGLINE = "Patient Care Management System · Heart & Multi-Specialty Clinic"
CLINIC_ADDRESS = "12 Wellness Avenue, Chennai, Tamil Nadu 600001, India"
CLINIC_PHONE = "+91 44 0000 0000"
CLINIC_EMAIL = "info@pcms-hs.local"
CLINIC_WEB = "www.pcms-hs.local"


def reportlab_available() -> bool:
    try:
        import reportlab  # noqa: F401
        return True
    except ImportError:
        return False


def safe_generate(rx: dict):
    """Return PDF bytes, or None if reportlab is missing / generation fails.
    Views should use this so a PDF problem never breaks the page."""
    try:
        return generate_prescription_pdf(rx)
    except Exception:
        log.exception("prescription PDF generation failed for rx=%s", rx.get("id"))
        return None


def _esc(value) -> str:
    """Escapes text for safe insertion into a reportlab Paragraph. reportlab
    Paragraphs use a small XML-like markup language (<b>, <br/>, etc.) — any
    '<', '>', or '&' in DATA (a doctor's typed diagnosis, a patient's name,
    free-typed dosage instructions, ...) is otherwise interpreted as markup
    rather than shown as literal text, which can silently drop or mangle
    content (e.g. 'Dr. <script>alert(1)</script> & Sons' would render as
    just 'Dr. alert(1) & Sons' — the tag "eaten" as an unrecognized markup
    element, its inner text kept). Always call this on raw field values
    before putting them in an f-string that becomes Paragraph text; never
    call it on the literal markup (<b>, <br/>, &amp;) this file writes
    intentionally.
    """
    if value is None:
        return ""
    return (
        str(value)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


def _medicine_photo_flowable(medicine_id):
    """A small (14mm) thumbnail Image flowable for the Rx table, or "" if
    this medicine has no uploaded photo — callers should fall back to a
    blank cell in that case, never leave the cell truly empty (reportlab
    dislikes a bare None inside table data)."""
    if not medicine_id:
        return ""
    try:
        from io import BytesIO

        from reportlab.lib.units import mm
        from reportlab.platypus import Image

        from services import pharmacy_service
        data, mime = pharmacy_service.medicine_photo_bytes(medicine_id)
        if not data:
            return ""
        buf = BytesIO(data)
        return Image(buf, width=14 * mm, height=14 * mm)
    except Exception:
        return ""


def _advice_lines(advice: str):
    """Splits free-typed advice into clean bullet lines — one per newline,
    stray leading '-'/'•' stripped so it doesn't double up with the bullet
    the PDF itself draws."""
    if not advice or not advice.strip():
        return []
    return [ln.strip("-•").strip() for ln in advice.splitlines() if ln.strip()]


def _badge_drawing(size_mm=15):
    """A simple drawn clinic badge (rounded square + a white cross) standing
    in for an uploaded logo image."""
    from reportlab.graphics.shapes import Drawing, Rect, String
    from reportlab.lib import colors
    from reportlab.lib.units import mm

    size = size_mm * mm
    dr = Drawing(size, size)
    primary = colors.HexColor("#2563EB")
    dr.add(Rect(0, 0, size, size, rx=4, ry=4, fillColor=primary, strokeColor=None))
    dr.add(String(size / 2, size / 2 - 5, "+", textAnchor="middle", fontName="Helvetica-Bold",
                   fontSize=size * 0.62, fillColor=colors.white))
    return dr


def _seal_drawing(diameter_mm=20):
    """A simple drawn circular clinic seal — two concentric circles and the
    clinic initials — so the footer looks signed-and-sealed without needing
    an uploaded logo/stamp image."""
    from reportlab.graphics.shapes import Circle, Drawing, String
    from reportlab.lib import colors
    from reportlab.lib.units import mm

    d = diameter_mm * mm
    dr = Drawing(d, d)
    primary = colors.HexColor("#2563EB")
    dr.add(Circle(d / 2, d / 2, d / 2 - 1, strokeColor=primary, strokeWidth=1.2, fillColor=None))
    dr.add(Circle(d / 2, d / 2, d / 2 - 4, strokeColor=primary, strokeWidth=0.6, fillColor=None))
    dr.add(String(d / 2, d / 2 + 1, "PCMS-HS", textAnchor="middle", fontName="Helvetica-Bold",
                   fontSize=6.5, fillColor=primary))
    dr.add(String(d / 2, d / 2 - 6, "CLINIC", textAnchor="middle", fontName="Helvetica",
                   fontSize=5, fillColor=primary))
    return dr


def _barcode_drawing(seed_text: str, width_mm=42, height_mm=10):
    """A purely DECORATIVE bar pattern (not a real, scannable barcode symbology
    — that would need an extra dependency and encode/verify logic well beyond
    what a prescription needs). Bar widths are deterministically derived from
    the Rx code so the same prescription always renders the same pattern —
    purely for the "official document" look."""
    from reportlab.graphics.shapes import Drawing, Rect
    from reportlab.lib import colors
    from reportlab.lib.units import mm

    w, h = width_mm * mm, height_mm * mm
    dr = Drawing(w, h)
    seed = sum(ord(c) for c in (seed_text or "PCMS-HS")) or 1
    x = 0.0
    i = 0
    while x < w:
        seed = (seed * 1103515245 + 12345 + i) & 0x7FFFFFFF
        bar_w = (0.6 + (seed % 5) * 0.35) * mm
        if i % 2 == 0:
            dr.add(Rect(x, 0, min(bar_w, w - x), h, fillColor=colors.HexColor("#0F172A"), strokeColor=None))
        x += bar_w
        i += 1
    return dr


def generate_prescription_pdf(rx: dict) -> bytes:
    """rx = the dict from services.prescription_service.get_full(). Raises if
    reportlab is not installed — call safe_generate() instead in views."""
    from io import BytesIO

    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import (
        HRFlowable, ListFlowable, ListItem, Paragraph, SimpleDocTemplate,
        Spacer, Table, TableStyle,
    )

    PRIMARY = colors.HexColor("#2563EB")
    INK = colors.HexColor("#0F172A")
    MUTED = colors.HexColor("#64748B")
    LINE = colors.HexColor("#E2E8F0")
    TINT = colors.HexColor("#EFF6FF")

    ss = getSampleStyleSheet()
    ss.add(ParagraphStyle("ClinicTitle", parent=ss["Title"], fontSize=17, textColor=PRIMARY, leading=19, alignment=0))
    ss.add(ParagraphStyle("Tag", fontSize=8.5, textColor=MUTED, leading=11))
    ss.add(ParagraphStyle("ContactRight", fontSize=8, textColor=INK, alignment=2, leading=11))
    ss.add(ParagraphStyle("Lbl", fontSize=7.5, textColor=MUTED, spaceAfter=1))
    ss.add(ParagraphStyle("Val", fontSize=10, textColor=INK, spaceAfter=1, leading=13))
    ss.add(ParagraphStyle("ValHighlight", fontSize=11, textColor=PRIMARY, fontName="Helvetica-Bold",
                           spaceAfter=1, leading=14))
    ss.add(ParagraphStyle("SectionHead", fontSize=9, textColor=PRIMARY, fontName="Helvetica-Bold"))
    ss.add(ParagraphStyle("RxTag", fontSize=11, textColor=colors.white, fontName="Helvetica-Bold", alignment=1))
    ss.add(ParagraphStyle("RxNo", fontSize=8, textColor=colors.white, alignment=1))
    ss.add(ParagraphStyle("DiagVal", fontSize=11, textColor=INK, leading=14))
    ss.add(ParagraphStyle("VitalLbl", fontSize=7, textColor=MUTED, alignment=1))
    ss.add(ParagraphStyle("VitalVal", fontSize=9.5, textColor=INK, fontName="Helvetica-Bold", alignment=1))
    ss.add(ParagraphStyle("Cell", fontSize=9, textColor=INK, leading=11.5))
    ss.add(ParagraphStyle("CellB", fontSize=9, textColor=INK, leading=11.5, fontName="Helvetica-Bold"))
    ss.add(ParagraphStyle("RxScript", fontSize=18, textColor=PRIMARY, fontName="Helvetica-BoldOblique"))
    ss.add(ParagraphStyle("Foot", fontSize=7.5, textColor=MUTED, leading=10))
    ss.add(ParagraphStyle("Sign", fontSize=9.5, textColor=INK, alignment=2, leading=12))
    ss.add(ParagraphStyle("AdviceHead", fontSize=9.5, textColor=PRIMARY, fontName="Helvetica-Bold"))
    ss.add(ParagraphStyle("AdviceItem", fontSize=9, textColor=INK, leading=12))
    ss.add(ParagraphStyle("FollowLbl", fontSize=7.5, textColor=MUTED))
    ss.add(ParagraphStyle("FollowVal", fontSize=10, textColor=INK, fontName="Helvetica-Bold"))

    buf = BytesIO()
    doc = SimpleDocTemplate(
        buf, pagesize=A4, topMargin=12 * mm, bottomMargin=12 * mm,
        leftMargin=14 * mm, rightMargin=14 * mm, title=f"Prescription {rx.get('rx_code', '')}",
    )
    story = []

    # ================= Letterhead =================
    badge = _badge_drawing()
    name_block = [Paragraph(CLINIC_NAME, ss["ClinicTitle"]), Paragraph(CLINIC_TAGLINE, ss["Tag"])]
    left_head = Table([[badge, name_block]], colWidths=[17 * mm, 78 * mm])
    left_head.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 0),
    ]))

    contact_block = Paragraph(
        f"{CLINIC_ADDRESS}<br/>{CLINIC_PHONE}<br/>{CLINIC_EMAIL}<br/>{CLINIC_WEB}", ss["ContactRight"],
    )

    rx_tag = Table(
        [[Paragraph("PRESCRIPTION", ss["RxTag"])],
         [Spacer(1, 3)],
         [_barcode_drawing(rx.get("rx_code", ""))],
         [Paragraph(_esc(rx.get("rx_code", "")), ss["RxNo"])]],
        colWidths=[46 * mm],
    )
    rx_tag.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), PRIMARY),
        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
        ("TOPPADDING", (0, 0), (0, 0), 6), ("BOTTOMPADDING", (0, -1), (0, -1), 6),
        ("TOPPADDING", (0, 2), (0, 2), 2), ("BOTTOMPADDING", (0, 2), (0, 2), 2),
    ]))

    head_table = Table([[left_head, contact_block, rx_tag]], colWidths=[95 * mm, 41 * mm, 46 * mm])
    head_table.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP")]))
    story.append(head_table)
    story.append(Spacer(1, 8))
    story.append(HRFlowable(width="100%", thickness=1.2, color=LINE))
    story.append(Spacer(1, 8))

    # ================= Doctor / Patient / Date boxes =================
    doctor_lines = [
        [Paragraph("DOCTOR DETAILS", ss["SectionHead"])],
        [Paragraph(f"Dr. {_esc(rx.get('doctor_name', '-'))}", ss["Val"])],
    ]
    if rx.get("doctor_qualification"):
        doctor_lines.append([Paragraph(_esc(rx["doctor_qualification"]), ss["Val"])])
    doctor_lines.append([Paragraph(_esc(rx.get("specialty", "")) or "-", ss["ValHighlight"])])
    doctor_box = Table(doctor_lines, colWidths=[58 * mm])
    doctor_box.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 1)]))

    patient_lines = [
        [Paragraph("PATIENT DETAILS", ss["SectionHead"])],
        [Paragraph(f"Name: {_esc(rx.get('patient_name', '-'))}", ss["Val"])],
        [Paragraph(f"Gender: {_esc(rx.get('patient_gender')) or '-'}", ss["Val"])],
    ]
    patient_box = Table(patient_lines, colWidths=[58 * mm])
    patient_box.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 1)]))

    date_box = Table(
        [[Paragraph("Date", ss["Lbl"])],
         [Paragraph(_esc(rx.get("date", "-")), ss["Val"])],
         [Paragraph("Prescription No", ss["Lbl"])],
         [Paragraph(_esc(rx.get("rx_code", "-")), ss["Val"])],
         [Paragraph("Valid Until", ss["Lbl"])],
         [Paragraph(_esc(rx.get("valid_until")) or "-", ss["ValHighlight"])]],
        colWidths=[50 * mm],
    )
    date_box.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 1)]))

    band = Table([[doctor_box, patient_box, date_box]], colWidths=[62 * mm, 62 * mm, 58 * mm])
    band.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), TINT),
        ("BOX", (0, 0), (-1, -1), 0.6, LINE),
        ("LINEAFTER", (0, 0), (0, -1), 0.6, LINE),
        ("LINEAFTER", (1, 0), (1, -1), 0.6, LINE),
        ("TOPPADDING", (0, 0), (-1, -1), 8),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
        ("LEFTPADDING", (0, 0), (-1, -1), 10),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
    ]))
    story.append(band)
    story.append(Spacer(1, 8))

    # ================= Diagnosis + vitals strip =================
    diag_para = Paragraph(f"<b>Diagnosis</b><br/>{rx.get('diagnosis') or 'Not specified'}", ss["DiagVal"])
    vitals = []
    if rx.get("vitals_bp"):
        vitals.append(("BP", rx["vitals_bp"]))
    if rx.get("vitals_pulse"):
        vitals.append(("Pulse", rx["vitals_pulse"]))

    if vitals:
        vit_cells = [Table([[Paragraph(lbl, ss["VitalLbl"])], [Paragraph(val, ss["VitalVal"])]], colWidths=[26 * mm])
                     for lbl, val in vitals]
        vit_container = Table([vit_cells], colWidths=[26 * mm] * len(vit_cells))
        diag_row = Table([[diag_para, vit_container]], colWidths=[122 * mm, 26 * mm * len(vit_cells)])
    else:
        diag_row = Table([[diag_para]], colWidths=[178 * mm])
    diag_row.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), TINT),
        ("BOX", (0, 0), (-1, -1), 0.6, LINE),
        ("TOPPADDING", (0, 0), (-1, -1), 8),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
        ("LEFTPADDING", (0, 0), (-1, -1), 10),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
    ]))
    story.append(diag_row)
    story.append(Spacer(1, 10))

    # ================= Rx medicine table =================
    rx_head = Table(
        [[Paragraph("Rx", ss["RxScript"]), Paragraph("PRESCRIBED MEDICINES", ss["SectionHead"])]],
        colWidths=[20 * mm, 158 * mm],
    )
    rx_head.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE")]))
    story.append(rx_head)
    story.append(Spacer(1, 4))

    head = [Paragraph(h, ss["CellB"]) for h in
            ["#", "", "Medicine", "Dosage", "Frequency", "Duration", "Qty", "Instructions"]]
    data = [head]
    row_heights = [None]
    for i, it in enumerate(rx.get("items", []), 1):
        med_name = it.get("medicine", "")
        form = it.get("form", "")
        med_cell = Paragraph(f"<b>{med_name}</b><br/><font size=7 color='#64748B'>{form}</font>", ss["Cell"])
        photo_cell = _medicine_photo_flowable(it.get("medicine_id"))
        data.append([
            Paragraph(str(i), ss["Cell"]),
            photo_cell,
            med_cell,
            Paragraph(it.get("dosage", "") or "-", ss["Cell"]),
            Paragraph(it.get("frequency", "") or "-", ss["Cell"]),
            Paragraph(it.get("duration", "") or "-", ss["Cell"]),
            Paragraph(str(it.get("qty") or "-"), ss["Cell"]),
            Paragraph(it.get("instructions", "") or "-", ss["Cell"]),
        ])
        row_heights.append(16 * mm if photo_cell else None)
    table = Table(
        data, colWidths=[7 * mm, 15 * mm, 33 * mm, 18 * mm, 24 * mm, 17 * mm, 10 * mm, 54 * mm],
        rowHeights=row_heights,
    )
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), PRIMARY),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, TINT]),
        ("GRID", (0, 0), (-1, -1), 0.4, LINE),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("ALIGN", (0, 1), (1, -1), "CENTER"),
    ]))
    story.append(table)
    story.append(Spacer(1, 12))

    # ================= Advice + follow-up =================
    advice_lines = _advice_lines(rx.get("advice", ""))
    advice_block = [Paragraph("Advice", ss["AdviceHead"])]
    if advice_lines:
        advice_block.append(ListFlowable(
            [ListItem(Paragraph(ln, ss["AdviceItem"]), leftIndent=8) for ln in advice_lines],
            bulletType="bullet", start="•", leftIndent=10,
        ))
    else:
        advice_block.append(Paragraph("—", ss["Cell"]))

    follow_block = Table(
        [[Paragraph("NEXT FOLLOW-UP", ss["FollowLbl"])],
         [Paragraph(f"{rx.get('valid_until') or 'As advised'}", ss["FollowVal"])],
         [Paragraph("(or as advised)", ss["Foot"])]],
        colWidths=[52 * mm],
    )
    follow_block.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), TINT),
        ("BOX", (0, 0), (-1, -1), 0.6, LINE),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
    ]))

    bottom_row = Table([[advice_block, follow_block]], colWidths=[122 * mm, 56 * mm])
    bottom_row.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP")]))
    story.append(bottom_row)
    story.append(Spacer(1, 22))

    # ================= Signature + drawn seal =================
    sig_lines = Table(
        [[Paragraph("______________________", ss["Sign"])],
         [Paragraph(f"<b>{rx.get('doctor_name', '')}</b>", ss["Sign"])],
         [Paragraph(f"{rx.get('specialty', '')} · Signature &amp; Seal", ss["Sign"])]],
        colWidths=[128 * mm],
    )
    seal = _seal_drawing()
    sig_row = Table([[seal, sig_lines]], colWidths=[24 * mm, 128 * mm])
    sig_row.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "BOTTOM"), ("ALIGN", (0, 0), (0, 0), "CENTER")]))
    story.append(sig_row)

    story.append(Spacer(1, 10))
    story.append(HRFlowable(width="100%", thickness=0.6, color=LINE))
    story.append(Spacer(1, 4))
    story.append(Paragraph(
        "This prescription is issued electronically through PCMS-HS. "
        "Dispense as directed. Keep out of reach of children.",
        ss["Foot"],
    ))

    doc.build(story)
    return buf.getvalue()
