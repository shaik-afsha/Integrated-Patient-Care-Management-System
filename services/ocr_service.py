"""OCR (Milestone 4) — PaddleOCR performs the actual text extraction, exactly
as required: "PaddleOCR must perform the actual text extraction. An LLM/RAG
model may be used later for explanation or question answering." This module
owns extraction and structuring; ai/smartcare_agent.py (the LLM/RAG layer)
is only ever handed the *already-extracted* text as conversation context —
it never sees the image and never performs the extraction itself.

Two supported inputs: a single image (jpg/jpeg/png) or a PDF (each page is
rasterized to an image, then OCR'd the same way). Guarded/lazy imports
throughout — PaddleOCR is a heavy optional dependency, so a machine without
it installed still runs the rest of the app fine; the chatbot just tells the
person OCR isn't set up yet instead of crashing.

Structuring is a plain heuristic, not an LLM call, per the spec's explicit
"do not use an NLP/LLM merely to perform the basic OCR extraction" — it
looks for "Label: value" / "Label - value" style lines (very common on
medicine packaging and lab reports) plus a few regex patterns for things
that are recognizable by shape rather than an explicit label (price, dates,
batch-like codes). Nothing here invents a field that wasn't actually read
from the image; nothing is hard-coded per medicine or report type.
"""
import logging
import re

log = logging.getLogger("smartcare.ocr")

_MAX_PDF_PAGES = 5  # a report/box photo is 1 page; cap defensively either way

# Recognized field labels we specifically look for (medicine + report vocab
# combined) — matched case-insensitively against the start of each OCR line.
# This list only helps PICK BETTER LABELS for lines that already look like
# "label: value" or "label value"; it never invents data.
_KNOWN_LABELS = [
    "medicine name", "brand name", "generic name", "composition", "strength",
    "dosage", "mrp", "price", "quantity", "qty", "no. of tablets", "tablets",
    "manufacturer", "mfd by", "manufactured by", "batch no", "batch",
    "mfg date", "manufacturing date", "exp date", "expiry date", "expiry",
    "usage", "instructions", "storage", "patient name", "test name", "result",
    "reference range", "ref range", "date", "age", "sex", "gender", "doctor name",
    "diagnosis", "hospital", "lab", "sample", "report date", "reg no",
]

_PRICE_RE = re.compile(r"(?:mrp|rs\.?|inr|₹)\s*[:\-]?\s*([\d,]+\.?\d*)", re.IGNORECASE)
_DATE_RE = re.compile(r"\b(\d{1,2}[/\-.]\d{1,2}[/\-.]\d{2,4}|\d{4}[/\-.]\d{1,2}[/\-.]\d{1,2})\b")
_BATCH_RE = re.compile(r"\b([A-Z]{1,4}\d{3,8}[A-Z]?)\b")

# ------------------------------------------------------- medicine-mode fields
# The exact field set/order the Milestone 4 spec asks for when the upload
# looks like a medicine/tablet box, distinct from the generic report
# structurer below. Every field is filled from a real regex/keyword match
# against the OCR'd lines, or explicitly "Not detected" — never invented,
# per "If a field cannot be detected from the image, show: 'Not detected'".
MEDICINE_FIELD_ORDER = [
    "Medicine", "Brand", "Composition", "Strength", "Dosage", "Form",
    "Quantity", "Manufacturer", "Batch No.", "Manufacturing Date",
    "Expiry Date", "MRP/Cost",
]
_FORM_WORDS = (
    "tablets", "tablet", "capsules", "capsule", "syrup", "injection",
    "cream", "ointment", "drops", "suspension", "gel", "lotion", "powder",
    "solution",
)
_MANUFACTURER_HINTS = (
    "ltd", "limited", "pvt", "private", "inc", "laboratories", "labs",
    # "pharm" (not just "pharma") — catches real manufacturer names built
    # as "<Word>pharm" (e.g. "Milpharm") as well as "...pharma"/
    # "pharmaceuticals"; confirmed real bug this fixes: "Milpharm" alone
    # doesn't contain "pharma" as a substring (no second 'a'), so it was
    # silently missed as a manufacturer despite being clearly printed on
    # the box, leaving the whole PACK DETAILS table empty when it was the
    # only pack-related field on that particular label.
    "pharm", "healthcare", "life sciences",
)
_STRENGTH_RE = re.compile(r"\b\d+(?:\.\d+)?\s*(?:mg|mcg|ml|g|%|iu)\b", re.IGNORECASE)
_QTY_RE = re.compile(
    r"\b(\d+\s*[x×]\s*\d+\b|\d+\s*(?:tablets?|capsules?|ml|g)\b)", re.IGNORECASE
)
_MFG_LABEL_RE = re.compile(r"\b(mfg|manufactur\w*)\b", re.IGNORECASE)
_EXP_LABEL_RE = re.compile(r"\b(exp\w*)\b", re.IGNORECASE)


def structure_medicine_fields(lines: list) -> tuple:
    """Parses OCR'd lines from a medicine/tablet-box photo into the exact
    field set the spec requires (MEDICINE_FIELD_ORDER), each either a real
    detected value or the literal string "Not detected" — never invented.
    Returns (fields_dict, leftover_lines) — leftover_lines is whatever text
    was read but didn't match any recognized field, so nothing extracted
    from the image is silently dropped (it still appears in the raw-OCR
    section).

    Simple, explainable, deterministic heuristics only — no LLM, matching
    "PaddleOCR must be responsible for extracting text... do not use an
    LLM to perform the actual OCR" (structuring plain OCR text into named
    fields is not OCR itself, but this function still makes zero LLM
    calls, so that line isn't even close to crossed)."""
    fields = {k: None for k in MEDICINE_FIELD_ORDER}
    used = set()

    def claim(key, idx, value):
        if fields[key] is None:
            fields[key] = value.strip()
            used.add(idx)
            return True
        return False

    # Pass 1: explicit "Label: value" lines — highest confidence, the
    # packaging itself named the field.
    label_map = {
        "composition": "Composition", "generic name": "Composition",
        "strength": "Strength", "dosage": "Dosage", "form": "Form",
        "quantity": "Quantity", "qty": "Quantity", "pack size": "Quantity",
        "manufacturer": "Manufacturer", "manufactured by": "Manufacturer",
        "mfd by": "Manufacturer", "marketed by": "Manufacturer",
        "batch": "Batch No.", "batch no": "Batch No.", "b.no": "Batch No.",
        "mfg date": "Manufacturing Date", "manufacturing date": "Manufacturing Date",
        "exp date": "Expiry Date", "expiry date": "Expiry Date", "expiry": "Expiry Date",
        "mrp": "MRP/Cost", "price": "MRP/Cost", "cost": "MRP/Cost",
        "brand": "Brand", "brand name": "Brand",
        "medicine name": "Medicine", "medicine": "Medicine",
    }
    for idx, line in enumerate(lines):
        m = re.match(r"^(.{2,30}?)\s*(?::\s*|\s-\s)(.+)$", line)
        if not m:
            continue
        raw_label = m.group(1).strip().lower().strip(":-").strip()
        value = m.group(2).strip()
        if not value:
            continue
        for key_phrase, field in label_map.items():
            if raw_label == key_phrase or raw_label.startswith(key_phrase):
                claim(field, idx, value)
                break

    # Pass 2: shape-based detection for lines with no explicit label —
    # order matters (most specific pattern first) so e.g. a batch code
    # doesn't get mistaken for a date.
    for idx, line in enumerate(lines):
        if idx in used:
            continue
        low = line.lower()

        if fields["MRP/Cost"] is None and _PRICE_RE.search(line):
            claim("MRP/Cost", idx, _PRICE_RE.search(line).group(0))
            continue

        # A registered-trademark/trademark symbol is a strong, low-risk
        # signal for a brand name (real packaging almost never puts ®/™
        # anywhere except right after the brand) — much more reliable than
        # guessing brand from an unmarked line's position, which is why
        # the earlier position-only guess was removed.
        if fields["Brand"] is None and ("®" in line or "™" in line) and len(line) < 40:
            claim("Brand", idx, line.replace("®", "").replace("™", "").strip())
            continue

        if _MFG_LABEL_RE.search(low) and _DATE_RE.search(line) and fields["Manufacturing Date"] is None:
            claim("Manufacturing Date", idx, _DATE_RE.search(line).group(0))
            continue
        if _EXP_LABEL_RE.search(low) and _DATE_RE.search(line) and fields["Expiry Date"] is None:
            claim("Expiry Date", idx, _DATE_RE.search(line).group(0))
            continue
        if _DATE_RE.search(line) and fields["Expiry Date"] is None and "exp" in low:
            claim("Expiry Date", idx, _DATE_RE.search(line).group(0))
            continue

        if fields["Batch No."] is None and _BATCH_RE.search(line) and len(line) < 30:
            claim("Batch No.", idx, _BATCH_RE.search(line).group(0))
            continue

        if fields["Quantity"] is None and _QTY_RE.search(line):
            claim("Quantity", idx, _QTY_RE.search(line).group(0))
            continue

        # A line with a strength pattern (mg/ml/%) is usually the medicine
        # name/composition line, even if it ALSO contains a form word
        # ("PARACETAMOL 500 MG TABLETS") — claimed here, before the plain
        # form-word check below, so that richer line becomes Medicine/
        # Composition rather than being swallowed whole as just "Form".
        # BUT a line that's basically JUST the strength value on its own
        # ("20 mg", nothing else) is Strength, not a medicine name — real
        # bug this fixes: that used to overwrite Medicine with "20 mg"
        # whenever the actual name appeared on a separate line, which is
        # very common on real packaging (name and strength are almost
        # always printed on separate lines/font sizes).
        strength_m = _STRENGTH_RE.search(line)
        if strength_m and len(line) < 60:
            leftover_chars = line.replace(strength_m.group(0), "").strip(" .,:-")
            if len(leftover_chars) <= 2:
                if fields["Strength"] is None:
                    claim("Strength", idx, strength_m.group(0))
                    continue
            elif fields["Medicine"] is None:
                claim("Medicine", idx, line)
                continue
            elif fields["Composition"] is None:
                claim("Composition", idx, line)
            continue

        if fields["Form"] is None and any(w in low for w in _FORM_WORDS) and len(line) < 40:
            claim("Form", idx, line)
            continue

        if fields["Manufacturer"] is None and any(h in low for h in _MANUFACTURER_HINTS):
            claim("Manufacturer", idx, line)
            continue

    # A line already claimed for Medicine/Composition can still separately
    # tell us the Form (e.g. "PARACETAMOL 500 MG TABLETS" is claimed above
    # as Medicine, but the word "Tablets" inside it is real Form info that
    # would otherwise be lost) — a second, narrower pass just for that.
    if fields["Form"] is None:
        for line in lines:
            low = line.lower()
            for w in _FORM_WORDS:
                if w in low:
                    fields["Form"] = w.title() + ("s" if not w.endswith("s") else "")
                    break
            if fields["Form"] is not None:
                break

    # Pass 3: Medicine — real packaging almost never prints "Medicine
    # Name:" as an explicit label; the name is just prominent unlabeled
    # text somewhere on the box. Two tiers, most reliable first: a
    # leftover line that IS a drug-name-shaped single word/short phrase
    # (letters only, capitalized, no punctuation — "Omeprazole", not
    # "Treats Frequent Heartburn!") beats a marketing-copy sentence that
    # merely happens to be short. Only falls back to "any short leftover
    # line" if no name-shaped candidate exists at all.
    leftover = [(i, ln) for i, ln in enumerate(lines) if i not in used]
    _NAME_SHAPE_RE = re.compile(r"^[A-Z][a-zA-Z\-]{2,24}$")
    if fields["Medicine"] is None:
        for idx, line in leftover:
            if idx in used:
                continue
            if _NAME_SHAPE_RE.match(line.strip()):
                claim("Medicine", idx, line.strip())
                break
    if fields["Medicine"] is None:
        for idx, line in leftover:
            if idx in used:
                continue
            low = line.lower()
            if 2 <= len(line) <= 45 and not any(h in low for h in _MANUFACTURER_HINTS) \
                    and not any(w == low.strip() for w in _FORM_WORDS) \
                    and "!" not in line and "?" not in line:
                claim("Medicine", idx, line)
                break
    # Brand deliberately gets NO further positional guess beyond the ®/™
    # signal above — unlabeled packaging text is genuinely ambiguous
    # between brand name, indication text ("for cold & allergy"), and
    # other copy, and guessing wrong here is worse than an honest "Not
    # detected" per the spec's explicit "do not invent information".

    for key in fields:
        if fields[key] is None:
            fields[key] = "Not detected"

    remaining = [ln for i, ln in enumerate(lines) if i not in used]
    return fields, remaining


# Which fields belong in which of the two spec-required tables — the drug
# itself (MEDICATION_DETAILS_FIELDS) vs. the physical pack/production info
# (PACK_DETAILS_FIELDS). Same underlying data as MEDICINE_FIELD_ORDER,
# just grouped for the two-table card layout.
MEDICATION_DETAILS_FIELDS = ["Medicine", "Composition", "Strength", "Dosage", "Form", "Quantity"]
PACK_DETAILS_FIELDS = ["Brand", "Manufacturer", "Batch No.", "Manufacturing Date", "Expiry Date", "MRP/Cost"]


def _raw_ocr_section(raw_text: str) -> str:
    """A collapsible 'Raw text extracted by OCR' section, per the spec's
    explicit requirement that the raw OCR output stay visible (not hidden
    completely) so "the evaluator should be able to see that OCR was
    genuinely performed." Real HTML <details>/<summary> — the caller must
    render this with st.markdown(..., unsafe_allow_html=True) (Streamlit's
    st.write() alone won't render/collapse raw HTML). The raw OCR text
    itself is HTML-escaped before being embedded — it comes from a
    photographed label, not a trusted source, so it must never be
    interpreted as markup even though the surrounding <details> wrapper is
    ours."""
    import html as _html
    safe = _html.escape(raw_text or "(no text read)")
    return (
        f"<details><summary>Raw text extracted by OCR</summary>\n\n"
        f"<pre style='white-space:pre-wrap;font-size:0.82rem;'>{safe}</pre>\n"
        f"</details>"
    )


_FREQUENCY_RE = re.compile(
    r"\b(once|twice|thrice|[1-4]\s*times?)\s+(?:a\s+)?(?:day|daily)\b|"
    r"\bonce\s+at\s+night\b|\btwice\s+a\s+day\b|\bevery\s+\d+\s*h(?:ou)?rs?\b|"
    r"\bOD\b|\bBD\b|\bTDS\b|\bQID\b", re.IGNORECASE,
)
_DURATION_RE = re.compile(r"\b\d+\s*(?:days?|weeks?|months?)\b", re.IGNORECASE)
_INSTRUCTION_HINTS = (
    "after food", "before food", "after meal", "before meal", "after dinner",
    "after breakfast", "with water", "empty stomach", "at bedtime",
    "as needed", "with food", "on empty stomach",
)
_PRESCRIPTION_HEADER_LABELS = {
    "doctor": "Doctor", "patient": "Patient", "specialty": "Specialty",
    "diagnosis": "Diagnosis", "date": "Date", "valid until": "Valid Until",
    "gender": "Gender/Phone", "gender / phone": "Gender/Phone",
}


def structure_prescription(lines: list) -> dict:
    """Parses OCR'd lines from a MULTI-MEDICINE prescription document (this
    app's own generated e-prescription PDF, or a similar Rx table from
    elsewhere) into header fields + a LIST of separate medication rows —
    NOT the single-medicine field dict structure_medicine_fields()
    produces.

    Real bug this exists to fix: feeding a prescription's OCR text through
    structure_medicine_fields() (built for ONE medicine box) caused fields
    from DIFFERENT medicines on the same prescription to get cross-
    assigned to a single card — e.g. "Medicine: Atorvastatin 20 mg" paired
    with "Composition: Metformin 500 mg", which are two entirely different
    drugs from two different rows of the same Rx table, incorrectly
    merged into one. This groups lines by which medicine-strength line
    they actually follow, so each row's dosage/frequency/duration/qty/
    instructions only ever attach to THAT row's medicine, never a
    different one.

    Matches this app's own known prescription PDF column order
    (services/report_service.py's rx table header: "#", "Medicine",
    "Dosage", "Frequency", "Duration", "Qty", "Instructions") when
    detectable, but doesn't assume a rigid position — a real rendered PDF
    table generally OCRs cleanly with reliable left-to-right, top-to-
    bottom reading order (unlike a photographed box), so grouping by
    "which medicine came right before this detail" is a solid, robust
    heuristic even without knowing exact column boundaries."""
    header = {}
    for line in lines:
        m = re.match(r"^(.{2,20}?)\s*(?::\s*|\s-\s)(.+)$", line)
        if not m:
            continue
        raw_label = m.group(1).strip().lower().strip(":-").strip()
        value = m.group(2).strip()
        if not value:
            continue
        for key_phrase, field in _PRESCRIPTION_HEADER_LABELS.items():
            if raw_label == key_phrase and field not in header:
                header[field] = value
                break

    items = []
    current = None
    for line in lines:
        low = line.lower()
        strength_m = _STRENGTH_RE.search(line)
        looks_like_new_medicine = (
            strength_m and len(line) < 60
            and not any(h in low for h in _INSTRUCTION_HINTS)
            and not _FREQUENCY_RE.search(line)
        )
        if looks_like_new_medicine:
            current = {"Medicine": line.strip(), "Dosage": None, "Frequency": None,
                       "Duration": None, "Qty": None, "Instructions": None}
            items.append(current)
            continue
        if current is None:
            continue  # header/preamble text before the first medicine line — not part of any row

        if current["Frequency"] is None and _FREQUENCY_RE.search(line):
            current["Frequency"] = line.strip()
        elif current["Duration"] is None and _DURATION_RE.search(line) and "tablet" not in low:
            current["Duration"] = _DURATION_RE.search(line).group(0)
        elif current["Instructions"] is None and any(h in low for h in _INSTRUCTION_HINTS):
            current["Instructions"] = line.strip()
        elif current["Dosage"] is None and re.match(r"^\d+\s*tablets?$", line.strip(), re.IGNORECASE):
            # "1 tablet" — how MUCH to take per dose. Checked before the
            # bare-number Qty match below so it isn't mistaken for the
            # separate "how many total were dispensed" quantity.
            current["Dosage"] = line.strip()
        elif current["Qty"] is None and re.match(r"^\d+$", line.strip()):
            # A bare number on its own line — this prescription table's Qty
            # column ("30", "60"), distinct from "N tablet(s)" (Dosage,
            # above) or a strength value (already claimed as part of the
            # Medicine line itself).
            current["Qty"] = line.strip()
        elif current["Qty"] is None and _QTY_RE.search(line):
            current["Qty"] = _QTY_RE.search(line).group(0)

    return {"header": header, "items": items}


def to_prescription_cards(parsed: dict, raw_text: str, filename: str = "") -> str:
    """Renders a parsed prescription (structure_prescription's output) as
    its own genuinely different layout — a header summary card + one row
    per medicine — rather than forcing it through the single-medicine
    Medication Details/Pack Details template, which is what caused the
    cross-contamination bug this function exists to avoid repeating."""
    import html as _html
    parts = []

    if filename:
        parts.append(f'<div style="color:#94A3B8;font-size:0.75rem;margin-bottom:10px;">{_html.escape(filename)}</div>')

    header = parsed["header"]
    if header:
        rows = "".join(
            f'<tr><td style="padding:7px 10px;color:#64748B;width:35%;">{_html.escape(k)}</td>'
            f'<td style="padding:7px 10px;color:#0F172A;font-weight:600;">{_html.escape(v)}</td></tr>'
            for k, v in header.items()
        )
        parts.append(
            f'<div style="font-weight:700;color:#0F172A;font-size:0.95rem;margin-bottom:8px;">📋 Prescription Summary</div>'
            f'<table style="width:100%;border-collapse:collapse;font-size:0.88rem;margin-bottom:16px;">{rows}</table>'
        )

    items = parsed["items"]
    if not items:
        parts.append(
            '<div style="color:#64748B;font-size:0.9rem;">I couldn\'t confidently identify individual '
            'medicines on this prescription — the scan may be unclear. The raw text below still has '
            'everything that was read.</div>'
        )
    else:
        parts.append('<div style="font-weight:700;color:#0F172A;font-size:0.85rem;margin:12px 0 8px;">MEDICATIONS</div>')
        for i, item in enumerate(items, 1):
            detail_rows = "".join(
                f'<tr><td style="padding:6px 10px;color:#64748B;width:32%;">{_html.escape(k)}</td>'
                f'<td style="padding:6px 10px;color:#0F172A;">{_html.escape(v)}</td></tr>'
                for k in ("Dosage", "Frequency", "Duration", "Qty", "Instructions")
                if (v := item.get(k))
            )
            parts.append(
                f'<div style="border:1px solid #E2E8F0;border-radius:10px;padding:12px 14px;margin-bottom:10px;">'
                f'<div style="font-weight:700;color:#0F172A;margin-bottom:4px;">💊 {i}. {_html.escape(item["Medicine"])}</div>'
                + (f'<table style="width:100%;border-collapse:collapse;font-size:0.85rem;">{detail_rows}</table>' if detail_rows else "")
                + '</div>'
            )

    parts.append(_raw_ocr_section(raw_text))
    return "\n\n".join(p for p in parts if p)


def _fields_table_html(title: str, fields: dict, keys: list) -> str:
    """One two-column HTML table for a subset of medicine fields — used
    twice (Medication Details, Pack Details per the spec's two-table
    layout). Per explicit request, a field that wasn't detected is left
    OUT entirely rather than shown as a "Not detected" row. Returns ""
    (nothing rendered) if none of this table's fields were detected, so an
    empty Pack Details card doesn't show up when, say, only the drug name
    was readable and nothing about the physical pack was."""
    import html as _html
    rows = [(k, fields.get(k)) for k in keys if fields.get(k) and fields.get(k) != "Not detected"]
    if not rows:
        return ""
    row_html = "\n".join(
        f'<tr><td style="padding:9px 12px;background:#F8FAFC;border:1px solid #E2E8F0;'
        f'color:#64748B;font-weight:600;width:42%;">{_html.escape(k)}</td>'
        f'<td style="padding:9px 12px;border:1px solid #E2E8F0;color:#0F172A;">{_html.escape(str(v))}</td></tr>'
        for k, v in rows
    )
    return (
        f'<div style="margin:18px 0 8px;color:#0F172A;font-weight:700;font-size:0.85rem;'
        f'letter-spacing:0.4px;">{_html.escape(title)}</div>'
        f'<table style="width:100%;border-collapse:collapse;font-size:0.9rem;">{row_html}</table>'
    )


def to_medicine_cards(fields: dict, usage: str = None, safety_bullets: list = None,
                       raw_text: str = "", image_data_uri: str = None, filename: str = "") -> str:
    """The full card-based OCR result layout: uploaded image -> medicine
    title card -> MEDICATION DETAILS table -> PACK DETAILS table ->
    "what this is used for" info card -> "safety notes" warning card ->
    collapsible raw OCR text. Every section is optional and simply omitted
    if there's nothing for it (no image for a PDF upload, no usage/safety
    text if the LLM explainer isn't configured, no Pack Details table if
    nothing pack-related was detected) — the layout never assumes a field
    exists, matching "the UI never crashes because a field is missing."
    All extracted text is HTML-escaped before embedding; this whole thing
    is rendered by the caller with unsafe_allow_html=True."""
    import html as _html

    parts = []

    if image_data_uri:
        alt_text = f"Photo of {filename}" if filename else "Uploaded medicine photo"
        parts.append(
            f'<div style="text-align:center;margin-bottom:6px;">'
            f'<img src="{image_data_uri}" alt="{_html.escape(alt_text)}" style="max-width:100%;max-height:320px;'
            f'border-radius:14px;border:1px solid #E2E8F0;box-shadow:0 1px 4px rgba(15,23,42,0.08);" />'
            f'</div>'
        )
    if filename:
        parts.append(
            f'<div style="text-align:center;color:#94A3B8;font-size:0.75rem;'
            f'margin-bottom:16px;">{_html.escape(filename)}</div>'
        )

    medicine_name = fields.get("Medicine") if fields.get("Medicine") not in (None, "Not detected") else None
    if medicine_name:
        desc_bits = []
        if fields.get("Quantity") not in (None, "Not detected"):
            desc_bits.append(fields["Quantity"])
        elif fields.get("Form") not in (None, "Not detected"):
            desc_bits.append(fields["Form"])
        if fields.get("Manufacturer") not in (None, "Not detected"):
            desc_bits.append(f"manufactured by {fields['Manufacturer']}")
        desc = f"Pack of {medicine_name}" + (", " + ", ".join(desc_bits) if desc_bits else "") + "."
        parts.append(
            f'<div style="font-size:1.05rem;font-weight:700;color:#0F172A;margin-bottom:4px;">'
            f'💊 {_html.escape(medicine_name)}</div>'
            f'<div style="color:#475569;font-size:0.88rem;margin-bottom:8px;">{_html.escape(desc)}</div>'
        )

    med_table = _fields_table_html("MEDICATION DETAILS", fields, MEDICATION_DETAILS_FIELDS)
    pack_table = _fields_table_html("PACK DETAILS", fields, PACK_DETAILS_FIELDS)
    if not med_table and not pack_table:
        parts.append(
            '<div style="color:#64748B;font-size:0.9rem;">I couldn\'t confidently identify any '
            'specific fields from this image — the photo may be blurry, at an angle, or the text '
            'too small. Try a clearer, well-lit, straight-on photo of the label.</div>'
        )
    parts.append(med_table)
    parts.append(pack_table)

    if usage:
        parts.append(
            f'<div style="margin:18px 0 0;background:#EFF6FF;border:1px solid #BFDBFE;'
            f'border-radius:10px;padding:14px 16px;">'
            f'<div style="color:#1D4ED8;font-weight:700;font-size:0.85rem;margin-bottom:6px;">'
            f'ℹ️ WHAT THIS IS USED FOR</div>'
            f'<div style="color:#1E3A5F;font-size:0.88rem;line-height:1.55;">{_html.escape(usage)}</div>'
            f'</div>'
        )
    if safety_bullets:
        bullets_html = "".join(f'<li style="margin-bottom:4px;">{_html.escape(b)}</li>' for b in safety_bullets)
        parts.append(
            f'<div style="margin:14px 0 0;background:#FEF3C7;border:1px solid #FDE68A;'
            f'border-radius:10px;padding:14px 16px;">'
            f'<div style="color:#92400E;font-weight:700;font-size:0.85rem;margin-bottom:8px;">'
            f'⚠ SAFETY NOTES</div>'
            f'<ul style="color:#78350F;font-size:0.86rem;line-height:1.5;margin:0;padding-left:18px;">'
            f'{bullets_html}</ul></div>'
        )

    parts.append(_raw_ocr_section(raw_text))
    return "\n\n".join(p for p in parts if p)


def paddleocr_available() -> bool:
    try:
        import paddleocr  # noqa: F401
        return True
    except ImportError:
        return False


def pdf_render_available() -> bool:
    try:
        import pypdfium2  # noqa: F401
        return True
    except ImportError:
        return False


_ocr_engine = None


def _get_engine():
    """Lazily builds (and caches) one PaddleOCR engine for the process —
    loading the model is the expensive part, so this must not happen per
    request. CPU-only so this runs anywhere the rest of the app does, no
    CUDA required, matching the Milestone 4 requirement.

    PaddleOCR rewrote its constructor between the 2.x and 3.x release lines
    (the ``paddleocr`` package on PyPI installs 3.x today) — 3.x no longer
    accepts `use_gpu` / `show_log` (raises `ValueError: Unknown argument`,
    confirmed against the actually-installed package rather than assumed)
    and renamed `use_angle_cls` to `use_textline_orientation`, with CPU/GPU
    now selected via `device="cpu"`. This tries the current (3.x) call
    shape first and falls back to the legacy (2.x) shape only if that
    fails, so the app works against whichever version ends up installed
    instead of hard-coding one and silently breaking on the other.
    `use_doc_orientation_classify`/`use_doc_unwarping` are switched off —
    they're for deskewing full scanned documents, not needed for medicine
    boxes/report photos, and skipping them means two fewer models to
    download.

    `enable_mkldnn=False`: on CPU, PaddlePaddle 3.x defaults to running
    through Intel's oneDNN backend via its newer "PIR" execution path —
    and on some CPU/Paddle version combinations that combination genuinely
    crashes on real inference with
    `(Unimplemented) ConvertPirAttribute2RuntimeAttribute not support
    [pir::ArrayAttribute<pir::DoubleAttribute>]` (reproduced against a real
    install — not the model-download issue, a completely different,
    CPU-execution-path bug). `enable_mkldnn` is a real, accepted top-level
    PaddleOCR argument (confirmed directly against the installed package —
    unlike `enable_new_ir`, which it rejects as unknown) that switches CPU
    inference off that oneDNN/PIR path entirely, trading a little raw
    speed for actually working. If a future/older PaddleOCR version
    doesn't recognize `enable_mkldnn` either, retry once without it before
    falling back to the legacy 2.x shape — so a version that's fine
    without it still gets the modern, correct call shape instead of being
    dropped straight to the old API."""
    global _ocr_engine
    if _ocr_engine is None:
        from paddleocr import PaddleOCR
        modern_kwargs = dict(
            lang="en",
            use_textline_orientation=True,
            use_doc_orientation_classify=False,
            use_doc_unwarping=False,
            device="cpu",
            # PaddleOCR's text DETECTOR downscales its input to 960px on
            # the long side by DEFAULT (confirmed by reading the installed
            # paddlex predictor's own resize config) — meaning the
            # upscaling done in _preprocess_for_ocr above was being thrown
            # away internally before this fix, since anything larger than
            # 960px just got shrunk right back down before detection ran.
            # Raising this explicitly is what actually lets the higher-
            # resolution preprocessing help with small print on real
            # packaging photos. Capped at 1600 (not higher) to stay
            # reasonable on the spec's stated ~4GB-RAM CPU-only target —
            # this is a real memory/speed tradeoff, not free.
            text_det_limit_side_len=1600,
        )
        try:
            _ocr_engine = PaddleOCR(enable_mkldnn=False, **modern_kwargs)
        except (TypeError, ValueError) as e:
            if "enable_mkldnn" in str(e):
                try:
                    _ocr_engine = PaddleOCR(**modern_kwargs)
                except (TypeError, ValueError):
                    _ocr_engine = PaddleOCR(
                        use_angle_cls=True, lang="en", use_gpu=False, show_log=False,
                    )
            else:
                _ocr_engine = PaddleOCR(
                    use_angle_cls=True, lang="en", use_gpu=False, show_log=False,
                )
    return _ocr_engine


def _ocr_image_array(img_array) -> list:
    """Runs PaddleOCR on a numpy image array, returns a list of recognized
    text lines in reading order (top to bottom, as PaddleOCR reports them).

    Result shape also changed between versions: 3.x's `.predict()` returns
    a list of dict-like result objects with a `rec_texts` key (verified
    against the installed library's own `OCRResult`/pipeline source, not
    guessed); 2.x's `.ocr()` returns a nested
    `[[ [box, (text, confidence)], ... ]]` list. Branching on
    `hasattr(engine, "predict")` picks the right parsing for whichever
    version is actually installed."""
    engine = _get_engine()

    if hasattr(engine, "predict"):
        results = engine.predict(img_array)
        lines = []
        for res in results or []:
            try:
                texts = res["rec_texts"]
            except (TypeError, KeyError, IndexError):
                texts = getattr(res, "rec_texts", None) or []
            for text in texts:
                if text and str(text).strip():
                    lines.append(str(text).strip())
        return lines

    result = engine.ocr(img_array, cls=True)
    lines = []
    for page in result or []:
        for entry in page or []:
            # entry: [box_points, (text, confidence)]
            try:
                text = entry[1][0]
            except (IndexError, TypeError):
                continue
            if text and text.strip():
                lines.append(text.strip())
    return lines


_MODEL_DOWNLOAD_HINTS = (
    "model hoster", "no available model hosting", "connectivity", "download",
    "huggingface", "modelscope", "aistudio", "bcebos",
)
_ONEDNN_PIR_HINTS = (
    "onednn", "convertpirattribute", "pir::arrayattribute", "unimplemented",
)


def extract_text(file_bytes: bytes, mime_type: str):
    """Returns (lines: list[str], error: str | None). error is a short,
    user-safe message — never a raw exception/stack trace — set only when
    extraction genuinely couldn't happen (missing dependency, corrupted
    file, unreadable format); an image that's just blank/unreadable to OCR
    returns an empty list with no error, since that's not a failure, just
    nothing to report.

    The full exception is ALWAYS logged server-side either way (see
    log.exception below) — this function only decides what's SAFE and
    ACCURATE to say to the person on screen. Getting that distinction wrong
    in either direction is a real bug: a raw stack trace on screen is
    unprofessional and can leak internals, but folding every failure into
    one generic "your file is corrupted" message is actively misleading —
    PaddleOCR's very first run has to download its detection/recognition/
    orientation models (a few hundred MB, once), and if that download can't
    reach its model host, EVERY upload fails with an error that has nothing
    to do with the file at all. Telling the person "bad file" for a
    network/model problem sends them chasing the wrong fix."""
    if not paddleocr_available():
        return [], (
            "OCR isn't set up on this server yet (the `paddleocr` package isn't installed). "
            "Ask your admin to run `pip install -r requirements.txt`."
        )

    try:
        mime = (mime_type or "").lower()
        if "pdf" in mime:
            return _extract_pdf(file_bytes)
        return _extract_image(file_bytes)
    except Exception as e:  # noqa: BLE001
        log.exception("OCR extraction failed for a %s file", mime_type)
        msg = str(e).lower()
        if any(hint in msg for hint in _MODEL_DOWNLOAD_HINTS):
            return [], (
                "OCR couldn't download its recognition models — this only happens on the "
                "very first OCR run on this server (PaddleOCR needs to fetch ~a few hundred "
                "MB of models once, from HuggingFace/ModelScope/BOS) and needs a working "
                "internet connection to do it. This has nothing to do with your file — "
                "check the server's internet access and try again."
            )
        if any(hint in msg for hint in _ONEDNN_PIR_HINTS):
            return [], (
                "OCR's CPU engine hit a known PaddlePaddle/oneDNN compatibility issue on "
                "this machine. This has nothing to do with your file — restart the app "
                "after updating (the fix disables the conflicting oneDNN acceleration "
                "path); if it persists, run `python check_ocr_setup.py` for details."
            )
        return [], "Couldn't read that file — it may be corrupted or in an unsupported format."


def _preprocess_for_ocr(img):
    """Real preprocessing, not cosmetic — each step here is a known,
    concrete lever for OCR accuracy on real phone/camera photos of
    packaging, not something PaddleOCR does on its own:

    1. EXIF orientation correction — phones very often store a photo
       upright pixel-wise but tag it "rotate 90°" in EXIF metadata for the
       viewer to apply; without correcting this before handing pixels to
       PaddleOCR, the model can end up trying to read genuinely sideways
       text and fail on lines it would otherwise read fine.
    2. Upscaling small images — PaddleOCR's text detector struggles on
       small/low-res source photos where individual characters are only a
       few pixels tall; upscaling the whole image (LANCZOS, the highest-
       quality PIL resampling filter) before detection measurably improves
       small-text recall. Capped at ~1800px on the long side to stay
       reasonable on a ~4GB-RAM CPU-only box (the spec's own stated
       constraint) — this is a real memory/speed tradeoff, not free.
    3. A mild sharpness + contrast boost — real product photos are often
       slightly soft/low-contrast (phone auto-focus, glare, shadow); a
       modest boost helps character-edge detection without the artifacts
       an aggressive filter would introduce."""
    from PIL import Image, ImageEnhance, ImageOps

    img = ImageOps.exif_transpose(img) or img

    max_side = max(img.width, img.height)
    if max_side < 1000:
        scale = min(1800 / max_side, 3.0)
        new_size = (int(img.width * scale), int(img.height * scale))
        img = img.resize(new_size, Image.LANCZOS)

    img = ImageEnhance.Contrast(img).enhance(1.15)
    img = ImageEnhance.Sharpness(img).enhance(1.3)
    return img


def _extract_image(file_bytes: bytes):
    from io import BytesIO

    import numpy as np
    from PIL import Image, UnidentifiedImageError

    try:
        img = Image.open(BytesIO(file_bytes)).convert("RGB")
    except UnidentifiedImageError:
        return [], "That doesn't look like a valid image file."
    if img.width < 20 or img.height < 20:
        return [], "That image is too small to read anything from."

    img = _preprocess_for_ocr(img)
    lines = _ocr_image_array(np.array(img))
    return lines, None


def _extract_pdf(file_bytes: bytes):
    if not pdf_render_available():
        return [], (
            "PDF OCR isn't set up on this server yet (the `pypdfium2` package isn't "
            "installed). Ask your admin to run `pip install -r requirements.txt`, "
            "or upload the report as a photo/image instead."
        )
    import numpy as np
    import pypdfium2 as pdfium

    try:
        pdf = pdfium.PdfDocument(file_bytes)
    except Exception:
        return [], "Couldn't open that PDF — it may be corrupted or password-protected."

    all_lines = []
    page_count = min(len(pdf), _MAX_PDF_PAGES)
    for i in range(page_count):
        page = pdf[i]
        bitmap = page.render(scale=2.0)
        pil_img = bitmap.to_pil().convert("RGB")
        pil_img = _preprocess_for_ocr(pil_img)
        all_lines.extend(_ocr_image_array(np.array(pil_img)))
    if len(pdf) > _MAX_PDF_PAGES:
        all_lines.append(f"[Only the first {_MAX_PDF_PAGES} pages were processed.]")
    return all_lines, None


# --------------------------------------------------------------- structuring
def _best_label(raw_label: str) -> str:
    raw = raw_label.strip().lower().strip(":-").strip()
    for known in _KNOWN_LABELS:
        if raw == known or raw.startswith(known):
            return known.title()
    return raw_label.strip().strip(":-").strip().title() or "Info"


def structure_fields(lines: list) -> dict:
    """Turns raw OCR lines into an ordered field:value dict using simple,
    explainable heuristics — no LLM involved, per the Milestone 4 spec.
    Three passes, in order of confidence:
      1. "Label: value" or "Label - value" lines (most reliable — the image
         itself labeled the field).
      2. A known label word/phrase followed by a value on the same line
         with no separator (e.g. "MRP Rs.45.00").
      3. Regex-recognizable values with no label at all (price, a date,
         something batch-code-shaped) get a best-guess label.
    A line that matches nothing useful is kept as-is under "Other Text" so
    nothing extracted from the image is silently dropped.
    """
    fields = {}
    other = []

    for line in lines:
        matched = False

        m = re.match(r"^(.{2,30}?)\s*(?::\s*|\s-\s)(.+)$", line)
        if m and len(m.group(2).strip()) > 0:
            label, value = m.group(1), m.group(2).strip()
            fields[_best_label(label)] = value
            matched = True

        if not matched:
            lower = line.lower()
            for known in _KNOWN_LABELS:
                if lower.startswith(known) and len(line) > len(known) + 1:
                    value = line[len(known):].strip(" :-\t")
                    if value:
                        fields[known.title()] = value
                        matched = True
                        break

        if not matched:
            price_m = _PRICE_RE.search(line)
            date_m = _DATE_RE.search(line)
            batch_m = _BATCH_RE.search(line)
            if price_m and "Price / MRP" not in fields:
                fields["Price / MRP"] = price_m.group(0).strip()
                matched = True
            elif date_m and "Date" not in fields:
                fields["Date"] = date_m.group(0)
                matched = True
            elif batch_m and len(line) < 24 and "Batch / Code" not in fields:
                fields["Batch / Code"] = batch_m.group(0)
                matched = True

        if not matched:
            other.append(line)

    # Positional heuristic: real medicine packaging almost never prints
    # "Medicine Name:" as a label — the name/brand is just the biggest,
    # most prominent text near the top, with nothing marking it as such.
    # If neither an explicit name field nor a brand-like short unlabeled
    # line was captured above, take the first couple of short unmatched
    # lines as the likely product/brand name — flagged as "(from position
    # on packaging)" so it's clearly an inference, not something the image
    # explicitly labeled, and never silently presented as a confirmed field.
    if other and not any(k in fields for k in ("Medicine Name", "Brand Name", "Generic Name")):
        candidates = [ln for ln in other[:3] if 2 <= len(ln) <= 60]
        if candidates:
            fields["Likely Product / Brand Name (from position on packaging)"] = candidates[0]
            other = other[1:] if other[0] == candidates[0] else other

    if other:
        fields["Other Text"] = "; ".join(other[:12])

    return fields


def _escape_markdown_cell(text: str) -> str:
    """A literal '|' inside a table cell breaks Markdown table syntax (it
    reads as a new column boundary), and an embedded newline breaks the row
    entirely. Both are plausible in OCR output (misread characters, or text
    that genuinely contains a pipe/newline) — escape rather than assume it
    won't happen."""
    return str(text).replace("|", "\\|").replace("\n", " ").replace("\r", " ")


def to_markdown_table(fields: dict, title: str = "Extracted Information") -> str:
    """Renders the structured fields as a clean Markdown table, matching the
    Milestone 4 spec's required output shape."""
    if not fields:
        return f"**{title}**\n\nNo readable text was found in that file."
    rows = "\n".join(
        f"| {_escape_markdown_cell(label)} | {_escape_markdown_cell(value)} |"
        for label, value in fields.items()
    )
    return f"**{title}**\n\n| Field | Extracted Information |\n|---|---|\n{rows}"


def _medicine_table_md(fields: dict) -> str:
    """Plain-markdown 'Medication Details' table (no HTML) — used for
    process_upload()'s table_md return value, which any caller might
    display via plain st.write (no unsafe_allow_html). The richer,
    card-based views/chatbot_view.py flow uses to_medicine_cards()
    instead; this stays as the simple, safe fallback representation of
    the same data. Per explicit request, a field that wasn't detected is
    left OUT of the table entirely rather than shown as a "Not detected"
    row."""
    present = [(k, fields.get(k)) for k in MEDICINE_FIELD_ORDER if fields.get(k) and fields.get(k) != "Not detected"]
    if not present:
        return (
            "**Medication Details**\n\n"
            "I couldn't confidently identify any specific fields from this image — "
            "the photo may be blurry, at an angle, or the text too small. Try a "
            "clearer, well-lit, straight-on photo of the label."
        )
    rows = "\n".join(f"| {_escape_markdown_cell(k)} | {_escape_markdown_cell(v)} |" for k, v in present)
    return f"**Medication Details**\n\n| Detail | Value |\n|---|---|\n{rows}"


def _looks_like_prescription(lines: list) -> bool:
    """Content-based detection, not filename-based — real bug this
    prevents: a filename like 'RX-00003.pdf' is a reliable hint, but the
    same document re-uploaded as e.g. 'Screenshot.png' gives no filename
    signal at all, and a prescription is exactly the kind of document
    that MUST be told apart from a single medicine box regardless of what
    it's named — feeding a multi-medicine document through the
    single-medicine structurer is what caused two different drugs
    (Atorvastatin, Metformin) to get merged into one card. Counts
    distinct medicine-strength-shaped lines; 2 or more is a strong,
    low-false-positive signal that this is a multi-item document, since a
    single medicine box essentially never prints two different unrelated
    strength values."""
    candidates = [
        ln for ln in lines
        if _STRENGTH_RE.search(ln) and len(ln) < 60
        and not any(h in ln.lower() for h in _INSTRUCTION_HINTS)
        and not _FREQUENCY_RE.search(ln)
    ]
    return len(candidates) >= 2


def process_upload(file_bytes: bytes, mime_type: str, title: str = "Extracted Information",
                    kind: str = "report"):
    """One-call convenience wrapper: extract -> structure -> markdown table.
    kind="medicine" routes to the fixed Medication Details field set
    (structure_medicine_fields/_medicine_table_md) UNLESS the extracted
    text itself looks like a multi-medicine prescription
    (_looks_like_prescription) — in which case it's automatically
    upgraded to kind="prescription" regardless of what the caller
    requested, since content is a more reliable signal than a filename
    guess made before the file was even read. kind="report" (default)
    keeps the generic Label:value structurer, since lab reports don't
    have one fixed field shape the way a medicine box does. Returns a
    dict: {ok, lines, fields, table_md, raw_text, error, kind} — note the
    returned "kind" reflects what was ACTUALLY used, which the caller
    should check rather than assuming it matches what was requested."""
    lines, error = extract_text(file_bytes, mime_type)
    if error:
        return {"ok": False, "lines": [], "fields": {}, "table_md": "", "raw_text": "", "error": error, "kind": kind}

    if kind == "medicine" and _looks_like_prescription(lines):
        kind = "prescription"

    if kind == "prescription":
        parsed = structure_prescription(lines)
        table_md = to_prescription_cards(parsed, raw_text="\n".join(lines))
        fields = parsed  # not a flat dict here — {"header": {...}, "items": [...]}
    elif kind == "medicine":
        fields, _leftover = structure_medicine_fields(lines)
        table_md = _medicine_table_md(fields)
    else:
        fields = structure_fields(lines)
        table_md = to_markdown_table(fields, title=title)
    return {
        "ok": True, "lines": lines, "fields": fields, "table_md": table_md,
        "raw_text": "\n".join(lines), "error": None, "kind": kind,
    }
