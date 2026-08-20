"""Patient medical report uploads (Milestone 3): store the file, extract its
text (PDF text layer, or OCR for scanned PDFs/photos), and optionally ask the
LLM to explain it in plain language. Every heavy dependency (pypdf,
pytesseract, Pillow, the Groq client) is imported lazily and guarded, so the
rest of the app keeps working even on a machine that doesn't have OCR set up
yet — the patient still gets their file stored and can view/download it, just
without the automatic text extraction/summary until those libraries exist.

This module — not the chatbot — owns extraction, so the same extracted text
can be reused by SmartCare AI without re-processing the file (see
ai/smartcare_agent.py's report-aware tool, which reads extracted_text /
ai_summary straight out of the DB for the current patient only).
"""
import logging

from core.database import session_scope
from models.models import MedicalReport

log = logging.getLogger("smartcare.reports")

MAX_TEXT_CHARS = 12000  # keep what we store/summarize bounded


def ocr_available() -> bool:
    try:
        import pytesseract  # noqa: F401
        from PIL import Image  # noqa: F401
        return True
    except ImportError:
        return False


def pdf_text_available() -> bool:
    try:
        import pypdf  # noqa: F401
        return True
    except ImportError:
        return False


def _extract_text(file_bytes: bytes, mime_type: str) -> str:
    """Best-effort text extraction. Tries the PDF text layer first (fast,
    exact); if that yields nothing (a scanned PDF) or the file is an image,
    falls back to OCR. Returns "" if no extraction path is available rather
    than raising, so a failed/unsupported file still gets saved."""
    text = ""
    try:
        if "pdf" in (mime_type or "").lower():
            text = _extract_pdf_text(file_bytes)
            if not text.strip() and ocr_available():
                text = _ocr_pdf(file_bytes)
        elif (mime_type or "").startswith("image/"):
            text = _ocr_image(file_bytes)
    except Exception:
        log.exception("text extraction failed for a %s upload", mime_type)
        text = ""
    return text[:MAX_TEXT_CHARS]


def _extract_pdf_text(file_bytes: bytes) -> str:
    from io import BytesIO

    import pypdf
    reader = pypdf.PdfReader(BytesIO(file_bytes))
    return "\n".join((page.extract_text() or "") for page in reader.pages)


def _ocr_image(file_bytes: bytes) -> str:
    from io import BytesIO

    import pytesseract
    from PIL import Image
    img = Image.open(BytesIO(file_bytes))
    return pytesseract.image_to_string(img)


def _ocr_pdf(file_bytes: bytes) -> str:
    """Rasterizes each PDF page to an image and OCRs it — used for scanned
    reports that have no selectable text layer at all."""
    from io import BytesIO

    import pytesseract
    from PIL import Image

    try:
        import pypdfium2 as pdfium
        pdf = pdfium.PdfDocument(file_bytes)
        chunks = []
        for page in pdf:
            bitmap = page.render(scale=2.0)
            img = bitmap.to_pil()
            chunks.append(pytesseract.image_to_string(img))
        return "\n".join(chunks)
    except ImportError:
        # No PDF rasterizer available — skip OCR fallback gracefully.
        return ""


def _summarize(extracted_text: str) -> str:
    """Asks the configured LLM to explain the report in plain language. Never
    raises — returns "" if the LLM isn't configured or the call fails, so a
    report always saves even when a summary can't be produced right now."""
    if not extracted_text.strip():
        return ""
    try:
        from ai.llm import get_llm
        llm = get_llm()
        if llm is None:
            return ""
        from langchain_core.messages import HumanMessage, SystemMessage
        prompt = (
            "You are a careful medical-report explainer for a patient portal. "
            "Summarize the following medical report/prescription text in plain, "
            "reassuring, non-alarmist language a patient with no medical training "
            "can understand. Cover: what condition/results it describes, what "
            "medicines or treatment are mentioned, and any follow-up advice. "
            "Do not invent details that aren't in the text. Keep it under 200 words. "
            "End with: 'This is not a substitute for professional medical advice.'"
        )
        resp = llm.invoke([
            SystemMessage(content=prompt),
            HumanMessage(content=extracted_text[:MAX_TEXT_CHARS]),
        ])
        return (resp.content or "").strip()
    except Exception:
        log.exception("report summarization failed")
        return ""


# --------------------------------------------------------------- public API
def upload_report(patient_id, file_name, file_bytes, mime_type, summarize=True):
    extracted = _extract_text(file_bytes, mime_type)
    summary = _summarize(extracted) if summarize else ""
    with session_scope() as s:
        report = MedicalReport(
            patient_id=patient_id, file_name=file_name, mime_type=mime_type,
            file_data=file_bytes, extracted_text=extracted, ai_summary=summary,
        )
        s.add(report)
        s.flush()
        return True, report.id


def resummarize(report_id):
    """Re-run the AI summary (e.g. after the LLM was configured later)."""
    with session_scope() as s:
        r = s.query(MedicalReport).get(report_id)
        if not r:
            return False, "Report not found."
        r.ai_summary = _summarize(r.extracted_text or "")
    return True, "Summary refreshed."


def list_for_patient(patient_id):
    with session_scope() as s:
        rows = (
            s.query(MedicalReport)
            .filter(MedicalReport.patient_id == patient_id)
            .order_by(MedicalReport.uploaded_at.desc())
            .all()
        )
        return [
            {
                "id": r.id,
                "file_name": r.file_name,
                "mime_type": r.mime_type,
                "uploaded_at": r.uploaded_at.strftime("%Y-%m-%d %H:%M"),
                "has_text": bool(r.extracted_text and r.extracted_text.strip()),
                "has_summary": bool(r.ai_summary and r.ai_summary.strip()),
                "ai_summary": r.ai_summary or "",
            }
            for r in rows
        ]


def get_report(report_id):
    with session_scope() as s:
        r = s.query(MedicalReport).get(report_id)
        if not r:
            return None
        return {
            "id": r.id,
            "patient_id": r.patient_id,
            "file_name": r.file_name,
            "mime_type": r.mime_type,
            "file_data": r.file_data,
            "extracted_text": r.extracted_text or "",
            "ai_summary": r.ai_summary or "",
            "uploaded_at": r.uploaded_at.strftime("%Y-%m-%d %H:%M"),
        }


def delete_report(report_id, patient_id):
    """Deletes a report — patient_id is REQUIRED, not optional. Real bug
    this fixes, same pattern as appointment_service.cancel_appointment:
    the old `patient_id=None` default meant the ownership check was
    SILENTLY SKIPPED for any call site that forgot to pass it — for a
    destructive delete operation, that's a real IDOR gap that's now
    impossible to accidentally reintroduce. A future caller that forgets
    to pass patient_id gets an immediate TypeError, not a silent bypass."""
    with session_scope() as s:
        r = s.query(MedicalReport).get(report_id)
        if not r:
            return False, "Report not found."
        if r.patient_id != patient_id:
            return False, "Not authorized to delete this report."
        s.delete(r)
    return True, "Report deleted."
