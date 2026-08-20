"""Generate a downloadable PDF prescription. reportlab is imported lazily so the
rest of the app (and pharmacy/prescription pages) still work perfectly on a
machine where it isn't installed yet — safe_generate() just returns None and
the UI shows a friendly message instead of crashing.
"""
import logging

log = logging.getLogger("smartcare.report")

CLINIC_NAME = "IPCMS+"
CLINIC_TAGLINE = "Integrated Patient Care Management System"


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


def generate_prescription_pdf(rx: dict) -> bytes:
    """rx = the dict from services.prescription_service.get_full(). Raises if
    reportlab is not installed — call safe_generate() instead in views."""
    from io import BytesIO

    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import (
        HRFlowable, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle,
    )

    PRIMARY = colors.HexColor("#2563EB")
    INK = colors.HexColor("#0F172A")
    MUTED = colors.HexColor("#64748B")
    LINE = colors.HexColor("#E2E8F0")
    TINT = colors.HexColor("#EFF6FF")

    ss = getSampleStyleSheet()
    ss.add(ParagraphStyle("ClinicTitle", parent=ss["Title"], fontSize=20, textColor=PRIMARY, leading=22))
    ss.add(ParagraphStyle("Tag", fontSize=9, textColor=MUTED))
    ss.add(ParagraphStyle("Lbl", fontSize=8, textColor=MUTED, spaceAfter=1))
    ss.add(ParagraphStyle("Val", fontSize=10.5, textColor=INK, spaceAfter=2, leading=13))
    ss.add(ParagraphStyle("Cell", fontSize=9.5, textColor=INK, leading=12))
    ss.add(ParagraphStyle("CellB", fontSize=9.5, textColor=INK, leading=12, fontName="Helvetica-Bold"))
    ss.add(ParagraphStyle("Foot", fontSize=8, textColor=MUTED, leading=11))

    buf = BytesIO()
    doc = SimpleDocTemplate(
        buf, pagesize=A4, topMargin=16 * mm, bottomMargin=16 * mm,
        leftMargin=16 * mm, rightMargin=16 * mm, title=f"Prescription {rx.get('rx_code', '')}",
    )
    story = []

    story.append(Paragraph(f"+ {CLINIC_NAME}", ss["ClinicTitle"]))
    story.append(Paragraph(f"{CLINIC_TAGLINE} &nbsp;|&nbsp; {rx.get('rx_code', '')}", ss["Tag"]))
    story.append(Spacer(1, 6))
    story.append(HRFlowable(width="100%", thickness=1.5, color=PRIMARY))
    story.append(Spacer(1, 10))

    def field(label, value):
        return [Paragraph(label.upper(), ss["Lbl"]), Paragraph(value or "-", ss["Val"])]

    left = Table(
        [field("Doctor", rx.get("doctor_name", "")), field("Specialty", rx.get("specialty", ""))],
        colWidths=[86 * mm],
    )
    right = Table(
        [field("Patient", rx.get("patient_name", "")), field("Date", rx.get("date", ""))],
        colWidths=[86 * mm],
    )
    for t in (left, right):
        t.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 1)]))
    band = Table([[left, right]], colWidths=[89 * mm, 89 * mm])
    band.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), TINT),
        ("BOX", (0, 0), (-1, -1), 0.6, LINE),
        ("TOPPADDING", (0, 0), (-1, -1), 8),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
        ("LEFTPADDING", (0, 0), (-1, -1), 10),
    ]))
    story.append(band)
    story.append(Spacer(1, 8))
    story.append(Paragraph(f"<b>Diagnosis:</b> {rx.get('diagnosis') or 'Not specified'}", ss["Cell"]))
    story.append(Spacer(1, 10))

    head = [Paragraph(h, ss["CellB"]) for h in ["#", "Medicine", "Dosage", "Frequency", "Duration", "Instructions"]]
    data = [head]
    for i, it in enumerate(rx.get("items", []), 1):
        data.append([
            Paragraph(str(i), ss["Cell"]),
            Paragraph(it.get("medicine", ""), ss["Cell"]),
            Paragraph(it.get("dosage", "") or "-", ss["Cell"]),
            Paragraph(it.get("frequency", "") or "-", ss["Cell"]),
            Paragraph(it.get("duration", "") or "-", ss["Cell"]),
            Paragraph(it.get("instructions", "") or "-", ss["Cell"]),
        ])
    table = Table(data, colWidths=[8 * mm, 42 * mm, 26 * mm, 32 * mm, 26 * mm, 44 * mm])
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), PRIMARY),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, TINT]),
        ("GRID", (0, 0), (-1, -1), 0.4, LINE),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
    ]))
    story.append(table)
    story.append(Spacer(1, 16))
    story.append(HRFlowable(width="100%", thickness=0.6, color=LINE))
    story.append(Spacer(1, 4))
    story.append(Paragraph(
        "This prescription is issued electronically through IPCMS+. "
        "Dispense as directed. Keep out of reach of children.",
        ss["Foot"],
    ))

    doc.build(story)
    return buf.getvalue()
