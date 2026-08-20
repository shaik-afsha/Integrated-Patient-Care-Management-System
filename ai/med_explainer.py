"""Generates the "WHAT THIS IS USED FOR" / "SAFETY NOTES" sections that the
Milestone 4 spec requires directly below the OCR medication table.

This is deliberately separate from services/ocr_service.py: PaddleOCR does
the actual text extraction there with zero LLM involvement, exactly as the
spec requires ("PaddleOCR must be responsible for extracting text... do not
use an LLM to perform the actual OCR"). This module is the one narrow,
explicitly-permitted exception — "The LLM... may be used AFTER OCR only for
optional explanation/interpretation/formatting" — and it is only ever
handed the already-extracted OCR fields/text, never the image itself.

Grounding, not invention: the prompt below explicitly instructs the model
to answer only from the medicine it can identify by name/composition, to
say plainly when it can't identify the medicine rather than guessing, and
never to claim a cure — matching "Do not claim that the medicine will
'cure' a condition" and "based only on reliable extracted/available
information" from the spec. This still carries a small residual
hallucination risk inherent to any LLM call (a general pharmacology
answer about a real, named drug is not the same guarantee as text that
was literally printed on the box) — the mandatory disclaimer appended by
the caller exists specifically to cover that gap, not as decoration.
"""
import logging

log = logging.getLogger("smartcare.med_explainer")

_SYSTEM_PROMPT = """You are writing a short, cautious explanation for a patient who just \
photographed a medicine box in a healthcare app. You are given ONLY the text a PaddleOCR \
scan actually read off the packaging (some of it may be garbled or incomplete OCR output).

Rules:
- Base your answer on the medicine you can reasonably identify from the extracted name/ \
composition text below. If you cannot identify a real medicine from what's given, say so \
plainly instead of guessing.
- Never claim the medicine "cures" any condition — describe what it is generally used FOR.
- Keep it brief: 1-2 sentences for usage, 2-4 short bullet points for safety notes.
- Do not repeat the table data back verbatim.
- Do not diagnose the patient or recommend they take/stop any medicine.
- Output in exactly this format, nothing else:

USAGE: <1-2 sentences>
SAFETY:
- <point>
- <point>"""


def explain_medicine(fields: dict, raw_text: str):
    """Returns (usage_text, safety_bullets: list[str]) or (None, None) if no
    LLM is configured (caller falls back to a generic, invention-free
    disclaimer-only message in that case) or the call fails for any reason
    — this is a "nice to have" enrichment on top of the real OCR table,
    never something the rest of the upload flow depends on to function."""
    from ai.llm import get_llm

    llm = get_llm()
    if llm is None:
        return None, None

    field_lines = "\n".join(f"{k}: {v}" for k, v in fields.items() if v and v != "Not detected")
    context = f"Extracted fields:\n{field_lines}\n\nOther OCR text:\n{raw_text[:500]}"

    try:
        resp = llm.invoke([
            {"role": "system", "content": _SYSTEM_PROMPT},
            {"role": "user", "content": context},
        ])
        text = (resp.content or "").strip()
    except Exception:  # noqa: BLE001
        log.exception("med_explainer LLM call failed")
        return None, None

    usage = None
    bullets = []
    for line in text.splitlines():
        line = line.strip()
        if line.upper().startswith("USAGE:"):
            usage = line.split(":", 1)[1].strip()
        elif line.startswith("-"):
            bullets.append(line.lstrip("- ").strip())

    if not usage and not bullets:
        return None, None
    return usage, bullets
