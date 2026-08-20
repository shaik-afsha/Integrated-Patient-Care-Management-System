"""SmartCare AI — chat page, backed by the role-scoped tool-calling agent
in ai/smartcare_agent.py. Every factual claim it makes comes from a real
database query, never an invented number. Booking goes through the
deterministic wizard in ai/booking_flow.py — the LLM can only *open* it
(via the start_booking_flow signal), never write the appointment itself.
"""
import json

import streamlit as st

from core.config import settings
from core.database import session_scope
from models.models import ChatMessage
from views.components import brand_header, panel

SUGGESTIONS = {
    "patient": [
        "List the doctors",
        "What is my health condition?",
        "What is Paracetamol used for?",
        "Explain my prescription in simple language",
        "I'd like to book an appointment",
    ],
    "doctor": [
        "What's on my schedule today?",
        "How busy am I this week?",
        "What can I prescribe for a patient with fever?",
        "Explain my last prescription",
    ],
    "admin": [
        "Give me a clinic overview",
        "How many medicines are in the pharmacy?",
        "Which medicines have low stock?",
        "Which doctors are free today?",
    ],
}


def _load_history(user_id):
    with session_scope() as s:
        rows = (
            s.query(ChatMessage)
            .filter(ChatMessage.user_id == user_id)
            .order_by(ChatMessage.created_at)
            .all()
        )
        return [{"role": r.role, "content": r.content} for r in rows]


def _save_message(user_id, role, content):
    with session_scope() as s:
        s.add(ChatMessage(user_id=user_id, role=role, content=content))


def _clear_history(user_id):
    with session_scope() as s:
        s.query(ChatMessage).filter(ChatMessage.user_id == user_id).delete()
    st.session_state.chat_history = []
    st.session_state.pop("show_booking_wizard", None)


def _ensure_history_for_current_user(user):
    """Loads this user's own chat history — and reloads if a DIFFERENT user's
    history is currently sitting in session_state (e.g. admin logged in after
    a patient used the same browser tab earlier). Without this check, chat
    history — and each role's distinct chatbot — could bleed across accounts,
    since Streamlit's session_state persists across logins within one tab."""
    if (
        "chat_history" not in st.session_state
        or st.session_state.get("chat_history_owner") != user["id"]
    ):
        st.session_state.chat_history = _load_history(user["id"])
        st.session_state.chat_history_owner = user["id"]
        st.session_state.pop("show_booking_wizard", None)


def _stream_words(text):
    """Feed to st.write_stream for a live typing effect — the answer is
    already fully computed, this just reveals it progressively so a reply
    feels like a real-time response instead of snapping into view all at
    once, closer to how people expect a modern AI chat to behave."""
    import time
    for word in text.split(" "):
        yield word + " "
        time.sleep(0.012)


_SCRIPT_RANGES = [
    ("hi-IN", (0x0900, 0x097F)),   # Devanagari (Hindi, Marathi)
    ("bn-IN", (0x0980, 0x09FF)),   # Bengali
    ("pa-IN", (0x0A00, 0x0A7F)),   # Gurmukhi (Punjabi)
    ("gu-IN", (0x0A80, 0x0AFF)),   # Gujarati
    ("ta-IN", (0x0B80, 0x0BFF)),   # Tamil
    ("te-IN", (0x0C00, 0x0C7F)),   # Telugu
    ("kn-IN", (0x0C80, 0x0CFF)),   # Kannada
    ("ml-IN", (0x0D00, 0x0D7F)),   # Malayalam
    ("ur-PK", (0x0600, 0x06FF)),   # Arabic script (Urdu/Arabic)
]


def _detect_speech_lang(text: str) -> str:
    """Guesses a BCP-47 language tag from the text's Unicode script, so
    text-to-speech uses a voice that can actually pronounce it correctly —
    the browser's default voice is usually English-only and mangles Indian
    scripts otherwise. Falls back to English when the script is Latin or the
    signal is too weak to be confident."""
    counts = {code: 0 for code, _ in _SCRIPT_RANGES}
    for ch in text:
        cp = ord(ch)
        for code, (lo, hi) in _SCRIPT_RANGES:
            if lo <= cp <= hi:
                counts[code] += 1
                break
    best = max(counts, key=counts.get)
    return best if counts[best] > 2 else "en-US"


def _speech_text(md_text: str) -> str:
    """Converts Markdown into natural spoken text before it ever reaches
    speechSynthesis — without this, a reply containing an OCR results table
    would be read aloud as literal pipe characters and dashes ('pipe Field
    pipe Extracted Information pipe dash dash dash...'), which is exactly
    the failure mode the spec calls out. Tables become short 'Field: value.'
    sentences; every other Markdown marker (bold/italic/headers/bullets/
    links) is stripped down to plain words."""
    import re

    text = md_text

    # Drop the whole "Raw text extracted by OCR" collapsible block before
    # anything else — it's raw, often-garbled OCR text that's redundant
    # with the structured table already spoken from below; reading it
    # aloud verbatim would be noise, not signal.
    text = re.sub(r"<details>.*?</details>", " ", text, flags=re.DOTALL)

    # Markdown tables -> "Label: value. Label: value." sentences. Must run
    # BEFORE generic pipe/dash stripping below, since it depends on the
    # pipe-delimited structure to find rows.
    def _table_to_speech(match: "re.Match") -> str:
        block = match.group(0)
        rows = [ln.strip() for ln in block.splitlines() if ln.strip().startswith("|")]
        spoken = []
        for idx, row in enumerate(rows):
            cells = [c.strip() for c in row.strip("|").split("|")]
            if not cells or set("".join(cells).replace(" ", "")) <= set("-:"):
                continue  # the '|---|---|' separator row
            if idx == 0:
                continue  # the header row itself ("Field | Value") reads as noise, not content
            if len(cells) >= 2 and cells[0] and cells[1]:
                spoken.append(f"{cells[0]}: {cells[1]}.")
            elif cells and cells[0]:
                spoken.append(cells[0] + ".")
        return " ".join(spoken)

    text = re.sub(r"(?:^\|.*\|[ \t]*\n?)+", _table_to_speech, text, flags=re.MULTILINE)

    text = re.sub(r"<[^>]+>", " ", text)                               # any remaining raw HTML tags
    text = re.sub(r"```.*?```", " ", text, flags=re.DOTALL)          # code blocks
    text = re.sub(r"`([^`]+)`", r"\1", text)                          # inline code
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", " ", text)                 # images
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)              # links -> link text
    text = re.sub(r"^#{1,6}\s*", "", text, flags=re.MULTILINE)        # headers
    text = re.sub(r"\*\*\*([^*]+)\*\*\*", r"\1", text)                 # bold+italic
    text = re.sub(r"\*\*([^*]+)\*\*", r"\1", text)                     # bold
    text = re.sub(r"\*([^*]+)\*", r"\1", text)                         # italic
    text = re.sub(r"__([^_]+)__", r"\1", text)
    text = re.sub(r"(?<!\w)_([^_]+)_(?!\w)", r"\1", text)
    text = re.sub(r"^\s*[-*•]\s+", "", text, flags=re.MULTILINE)      # bullet markers
    text = re.sub(r"^\s*\d+\.\s+", "", text, flags=re.MULTILINE)      # numbered list markers
    text = re.sub(r"\|", ", ", text)                                  # any leftover pipes
    text = re.sub(r"-{3,}", " ", text)                                 # horizontal rules / separator dashes
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{2,}", ". ", text)
    text = re.sub(r"\n", ". ", text)
    text = re.sub(r"\.{2,}", ".", text)
    text = re.sub(r"\s+\.", ".", text)
    text = re.sub(r"[ \t]+", " ", text)
    return text.strip()


def _read_aloud_button(text, key, label="🔊 Read aloud"):
    """Client-side text-to-speech via the browser's Web Speech API, with the
    utterance's language set to match the reply's actual script (see
    _detect_speech_lang) so multilingual replies are pronounced correctly
    instead of read with a mismatched English voice. Uses components.v1.html
    (a real sandboxed iframe) instead of st.markdown, because st.markdown's
    HTML rendering can be inconsistent for interactive onclick JS depending
    on surrounding content — components.v1.html always renders raw HTML/JS
    exactly as given, with zero Markdown interpretation. Speaks _speech_text
    (Markdown stripped/converted), never the raw Markdown reply.

    Uses `window.parent.speechSynthesis`, NOT `window.speechSynthesis` — each
    components.html call renders in its OWN isolated iframe with its own
    separate `window`, so a plain `window.speechSynthesis.cancel()` called
    from a DIFFERENT button's iframe (e.g. Stop) never touches speech that
    was started from THIS iframe; only the shared parent page's
    speechSynthesis object is common to every button, which is what makes
    Stop/Mute actually able to silence audio a different button started."""
    import streamlit.components.v1 as components

    spoken = _speech_text(text)
    js_text = json.dumps(spoken)
    lang = _detect_speech_lang(spoken)
    html = f"""
    <button onclick='window.parent.speechSynthesis.cancel();
                     var u = new window.parent.SpeechSynthesisUtterance({js_text});
                     u.lang = {json.dumps(lang)};
                     window.parent.speechSynthesis.speak(u);'
            style="cursor:pointer;background:#EDE9FE;color:#4338CA;border:1px solid #C7D2FE;
                   border-radius:8px;padding:3px 12px;font-size:0.75rem;font-family:inherit;">
        {label}
    </button>
    """
    components.html(html, height=34)


def _auto_speak(text):
    """Fires text-to-speech automatically (no button click) — used right
    after a new assistant reply when the person has 'Auto-read replies'
    switched on, and by the Voice Assistant screen's SPEAKING stage. Same
    language-detection, Markdown-to-speech cleanup, and parent-window
    targeting (see _read_aloud_button) as the manual button, so a Stop/Mute
    click from a different iframe can actually cancel THIS speech."""
    import streamlit.components.v1 as components

    spoken = _speech_text(text)
    js_text = json.dumps(spoken)
    lang = _detect_speech_lang(spoken)
    components.html(
        f"""<script>
        window.parent.speechSynthesis.cancel();
        var u = new window.parent.SpeechSynthesisUtterance({js_text});
        u.lang = {json.dumps(lang)};
        window.parent.speechSynthesis.speak(u);
        </script>""",
        height=0,
    )


def _cancel_speech():
    """Immediately silences any TTS currently playing, from ANY button/
    iframe — see _read_aloud_button for why `window.parent.speechSynthesis`
    (not `window.speechSynthesis`) is required for this to actually work
    across separate components.html calls."""
    import streamlit.components.v1 as components
    components.html("<script>window.parent.speechSynthesis.cancel();</script>", height=0)


def _transcribe(audio_bytes) -> tuple:
    """Returns (text, detected_language) or (None, None) on failure. Uses
    verbose_json so Whisper also reports what language it heard — shown back
    to the person so they can trust (or catch) what was transcribed, which
    is exactly the kind of transparency that makes voice input feel accurate
    rather than a black box."""
    from groq import Groq
    # Same reliability fix as ai/llm.py's ChatGroq client — no timeout
    # here left a voice-input request able to hang indefinitely on a
    # network issue, unbounded. 30s comfortably covers a normal STT
    # request (audio clips here are short, spoken utterances, not long
    # recordings).
    client = Groq(api_key=settings.groq_api_key, timeout=30)
    transcript = client.audio.transcriptions.create(
        file=("clip.wav", audio_bytes),
        model="whisper-large-v3-turbo",
        response_format="verbose_json",
    )
    text = (getattr(transcript, "text", "") or "").strip()
    language = getattr(transcript, "language", "") or ""
    return (text or None), (language or None)


_ACCEPTED_OCR_TYPES = ["jpg", "jpeg", "png", "pdf"]
_MAX_UPLOAD_BYTES = 15 * 1_000_000  # keep in sync with .streamlit/config.toml's maxUploadSize


def _ocr_kind_label(filename: str) -> str:
    """A quick, non-authoritative guess at whether this looks like a
    medicine photo or a report — decides which structured field set to use
    (see services.ocr_service.process_upload's kind= param) and picks the
    table title/heading. Purely a filename heuristic (this app has no
    image-classification step), so it defaults to "medicine" — most
    uploads through this chatbot are medicine/tablet-box photos per the
    spec's primary use case — and only switches to "report" mode on a
    filename that clearly signals a lab/medical report. A prescription
    upload (e.g. this app's own generated "RX-00003.pdf") is requested as
    "medicine" here too — services.ocr_service.process_upload
    auto-upgrades to "prescription" based on the actual extracted content
    (multiple distinct medicines) rather than the filename, since content
    is far more reliable than a name guessed before the file is even
    read."""
    name = (filename or "").lower()
    if any(k in name for k in ("report", "lab", "test", "blood", "scan")):
        return "report"
    return "medicine"


_MED_DISCLAIMER = (
    "*This information is for general awareness only and does not replace "
    "advice from a qualified doctor or pharmacist. Always consult a "
    "healthcare professional before starting, stopping, or changing any "
    "medication.*"
)


def _raw_ocr_section(raw_text: str) -> str:
    """Thin re-export — see services.ocr_service._raw_ocr_section for the
    real implementation (moved there so services/ocr_service.py's own
    to_medicine_cards can build the same section without importing from
    the views layer)."""
    from services.ocr_service import _raw_ocr_section as _impl
    return _impl(raw_text)


def _ocr_disabled_notice():
    """Shown once, above the input bar, when paddleocr isn't installed —
    the native chat_input's attach ("+") button can't be conditionally
    hidden, so uploads would otherwise silently fail; this tells the person
    why up front instead of after they've already attached a file."""
    from services import ocr_service
    if not ocr_service.paddleocr_available():
        st.caption(
            "📎 File upload is available, but OCR isn't set up on this server yet "
            "(the `paddleocr` package isn't installed) — ask your admin to run "
            "`pip install -r requirements.txt`."
        )


def _image_data_uri(file_bytes: bytes, mime_type: str, max_dim: int = 640) -> str:
    """A downsized JPEG thumbnail as a base64 data: URI, embedded directly
    in the stored message content so the uploaded image keeps showing at
    the top of the OCR result on every reload — without needing a new DB
    column/file-storage system for image persistence, which the spec
    explicitly says not to add ('do not break... database'). Downsized
    (not the original) to keep the stored message a reasonable size — the
    full-resolution bytes were already used for the actual OCR extraction
    before this is called, so nothing about extraction quality is lost by
    only embedding a smaller preview afterward. Returns "" (skip the image
    section entirely) for non-image uploads (PDFs) or if decoding fails
    for any reason — never crashes the whole upload over a preview."""
    if "pdf" in (mime_type or "").lower():
        return ""
    try:
        import base64
        from io import BytesIO

        from PIL import Image
        img = Image.open(BytesIO(file_bytes)).convert("RGB")
        img.thumbnail((max_dim, max_dim), Image.LANCZOS)
        buf = BytesIO()
        img.save(buf, format="JPEG", quality=82)
        b64 = base64.b64encode(buf.getvalue()).decode("ascii")
        return f"data:image/jpeg;base64,{b64}"
    except Exception:  # noqa: BLE001
        return ""


def _process_ocr_upload(user, upload):
    """Runs OCR on one uploaded file (from the composed input bar's "＋"
    attach control) and posts the result into the conversation as an
    assistant message — same chat_history list and same DB persistence as
    a normal reply, so it appears exactly like part of the conversation
    rather than a separate feature bolted on. `upload` is a Streamlit
    UploadedFile."""
    from services import ocr_service

    if not ocr_service.paddleocr_available():
        st.error(
            "Can't read that file — OCR isn't set up on this server yet "
            "(the `paddleocr` package isn't installed)."
        )
        return

    # Defense-in-depth, not a duplicate of .streamlit/config.toml's
    # maxUploadSize=15 — that setting only takes effect if the server was
    # actually started with this config picked up (e.g. not the case for
    # every possible deployment/dev-override situation), so this checks
    # again explicitly rather than assuming it always applied. A very
    # large image would otherwise be handed straight into
    # _preprocess_for_ocr's upscaling step, which on the ~4GB-RAM
    # CPU-only target this project targets could be slow or memory-heavy.
    if len(upload.getvalue()) > _MAX_UPLOAD_BYTES:
        st.error(
            f"That file is too large ({len(upload.getvalue()) / 1_000_000:.1f} MB) — "
            f"please upload something under {_MAX_UPLOAD_BYTES // 1_000_000} MB."
        )
        return

    kind = _ocr_kind_label(upload.name)
    file_bytes = upload.getvalue()
    with st.spinner(f"Reading {upload.name} with OCR..."):
        result = ocr_service.process_upload(file_bytes, upload.type or "", kind=kind)

    if not result["ok"]:
        msg = f"📎 **{upload.name}**: {result['error']}"
        st.session_state.chat_history.append({"role": "assistant", "content": msg})
        _save_message(user["id"], "assistant", msg)
        return

    st.session_state.ocr_context = {
        "filename": upload.name, "raw_text": result["raw_text"], "table_md": result["table_md"],
    }

    # Branches on result["kind"], NOT the `kind` variable requested above —
    # process_upload can auto-upgrade "medicine" to "prescription" based on
    # the actual extracted content (multiple distinct medicines found),
    # which is only known after OCR has actually run. Using the stale
    # pre-OCR guess here would silently undo that upgrade and route a real
    # multi-medicine prescription back through the single-medicine card
    # template — exactly the cross-contamination bug this exists to avoid.
    actual_kind = result["kind"]

    if actual_kind == "prescription":
        note = (
            f"📎 Uploaded **{upload.name}** and extracted the following with OCR:\n\n"
            f"{result['table_md']}\n\n{_MED_DISCLAIMER}"
        )
    elif actual_kind == "medicine":
        from ai.med_explainer import explain_medicine
        usage, safety_bullets = explain_medicine(result["fields"], result["raw_text"])
        image_uri = _image_data_uri(file_bytes, upload.type or "")
        cards_html = ocr_service.to_medicine_cards(
            result["fields"], usage=usage, safety_bullets=safety_bullets,
            raw_text=result["raw_text"], image_data_uri=image_uri, filename=upload.name,
        )
        note = (
            f"📎 Uploaded **{upload.name}** and extracted the following with OCR:\n\n"
            f"{cards_html}\n\n{_MED_DISCLAIMER}"
        )
    else:
        note = (
            f"📎 Uploaded **{upload.name}** and extracted the following with OCR:\n\n"
            f"{result['table_md']}\n\n"
            f"You can now ask me questions about this — e.g. \"explain this report in simple "
            f"language\", or \"what are the important values\".\n\n"
            f"{_raw_ocr_section(result['raw_text'])}"
        )

    st.session_state.chat_history.append({"role": "assistant", "content": note})
    _save_message(user["id"], "assistant", note)


def _ocr_context_banner():
    """Shows what's currently 'attached' to the conversation for follow-up
    questions, with a way to detach it — so it's never a silent, invisible
    influence on the next answer. Also the spec's "ASK ABOUT THIS IMAGE"
    suggestion row — real clickable buttons (unlike the stored chat
    message, which is plain text/HTML and can't hold live widgets), shown
    for as long as this upload is the active follow-up context. Clicking
    one sends that exact question through the normal chat pipeline with
    the OCR context attached, same as typing it."""
    ctx = st.session_state.get("ocr_context")
    if not ctx:
        return
    c1, c2 = st.columns([5, 1])
    with c1:
        st.caption(f"📎 Using extracted text from **{ctx['filename']}** for follow-up questions.")
    with c2:
        if st.button("Detach", key="ocr_detach", width="stretch"):
            st.session_state.pop("ocr_context", None)
            st.rerun()

    st.caption("**Ask about this image**")
    suggestions = ["What is this used for?", "Explain this table", "Are there any side effects?", "When should I take it?"]
    cols = st.columns(len(suggestions))
    for col, q in zip(cols, suggestions):
        with col:
            if st.button(q, key=f"ocr_ask_{q}", width="stretch", type="secondary"):
                st.session_state["_pending_prompt"] = q
                st.rerun()


def _augment_with_ocr_context(history):
    """Returns a COPY of the recent history with the current OCR context
    (if any) prepended to the latest user message — only for what's sent to
    the LLM this turn, never mutating what's stored/displayed in the chat.
    This is the 'LLM used for explanation, not extraction' step: the model
    only ever sees text PaddleOCR already extracted, never the image."""
    ctx = st.session_state.get("ocr_context")
    if not ctx or not history:
        return history
    augmented = [dict(m) for m in history]
    last = augmented[-1]
    if last["role"] == "user":
        last["content"] = (
            f"[The patient previously uploaded a file named '{ctx['filename']}'. "
            f"Text extracted from it by OCR:]\n{ctx['raw_text']}\n\n"
            f"[Now answer this question about it, using ONLY the extracted text above — "
            f"if the answer isn't in the extracted text, say it wasn't found in the "
            f"document rather than guessing:]\n{last['content']}"
        )
    return augmented


def _stop_speaking_button(key):
    """An explicit Mute control — cancels any in-progress browser
    text-to-speech immediately, from ANY iframe (see _read_aloud_button for
    why `window.parent.speechSynthesis` is required). Separate from the
    auto-read toggle: the toggle controls whether FUTURE replies speak
    automatically, this button silences whatever is speaking RIGHT NOW,
    matching the ChatGPT-Voice-style Mute control the person specifically
    asked for."""
    import streamlit.components.v1 as components

    html = """
    <button onclick='window.parent.speechSynthesis.cancel();'
            style="cursor:pointer;background:#FEE2E2;color:#B91C1C;border:1px solid #FECACA;
                   border-radius:8px;padding:3px 12px;font-size:0.75rem;font-family:inherit;">
        🔇 Mute
    </button>
    """
    components.html(html, height=34)


_VOICE_STATE_META = {
    "idle": ("Tap the mic to speak", "#64748B", False),
    "listening": ("LISTENING", "#2563EB", True),
    "processing": ("PROCESSING...", "#7C3AED", True),
    "thinking": ("THINKING...", "#0D9488", True),
    "speaking": ("SPEAKING...", "#059669", True),
    "error": ("Sorry, I couldn't process that. Please try again.", "#DC2626", False),
}


def _inject_voice_fullpage_css():
    """Makes the Voice Assistant read as its own dedicated page — like
    ChatGPT's voice mode — rather than a box sitting inside the normal
    chat page. Streamlit doesn't have a real client-side router this app
    can navigate to (app.py switches "pages" by re-rendering a chosen view
    function into the same script run, not via a URL) — a `st.dialog` was
    also considered, but it caps out at a fixed max-width modal, not a true
    edge-to-edge screen. This gets the same visual result the honest way
    available here: while this screen is open, hide the sidebar/header/
    toolbar chrome and stretch the main content area edge-to-edge with a
    dark background, so nothing distinguishes it from a separate page. It
    only affects the DOM while `_voice_assistant_screen` is actually being
    rendered — closing the screen (✕) removes this block on the very next
    rerun and the normal app chrome is back."""
    st.markdown(
        """
        <style>
        [data-testid="stSidebar"], [data-testid="stHeader"], [data-testid="stToolbar"],
        [data-testid="stDecoration"], footer { display: none !important; }
        [data-testid="stAppViewContainer"] { background: #0B1220 !important; }
        [data-testid="stAppViewContainer"] .main .block-container {
            max-width: 640px !important; padding-top: 3vh !important;
        }
        [data-testid="stMainBlockContainer"] { padding-top: 3vh !important; }
        </style>
        """,
        unsafe_allow_html=True,
    )


def _voice_circle(stage: str):
    """The large animated central circle + state label — pure CSS animation
    (no image asset), color and pulse driven by the current state."""
    label, color, pulsing = _VOICE_STATE_META.get(stage, _VOICE_STATE_META["idle"])
    animation = "ipcms-voice-pulse 1.6s ease-in-out infinite" if pulsing else "none"
    st.markdown(
        f"""
        <div style="text-align:center;padding:8px 20px 28px;">
            <div style="width:220px;height:220px;border-radius:50%;margin:0 auto 26px;
                        background:radial-gradient(circle, {color}55 0%, {color}1f 55%, transparent 78%);
                        display:flex;align-items:center;justify-content:center;
                        animation:{animation};">
                <div style="width:128px;height:128px;border-radius:50%;background:{color};
                            box-shadow:0 0 48px {color}aa;"></div>
            </div>
            <div style="color:#E2E8F0;font-weight:700;letter-spacing:1.5px;font-size:1rem;">{label}</div>
        </div>
        <style>
        @keyframes ipcms-voice-pulse {{
            0%, 100% {{ transform: scale(1); opacity: 1; }}
            50% {{ transform: scale(1.16); opacity: 0.7; }}
        }}
        </style>
        """,
        unsafe_allow_html=True,
    )


def _voice_assistant_screen(user):
    """The dedicated, ChatGPT-Voice-style full interaction screen — opened by
    the blue waveform button. This is NOT a second chatbot: every question
    still goes through the exact same `run_agent()`, the exact same
    chat_history save calls, and the exact same booking-wizard signal as
    normal typed chat — this function only adds the dedicated listening/
    processing/thinking/speaking visual shell and drives the same pipeline
    hands-free instead of via st.chat_input.

    Three controls, as requested: Start (begin listening), Stop (cancel
    whatever's happening right now — recording, thinking, or speaking — and
    return to idle), Mute (silence speech immediately without resetting
    anything else). Closing the screen entirely is a small ✕ in the header,
    separate from these three, so it can't be hit by accident mid-flow.
    """
    _inject_voice_fullpage_css()
    st.session_state.setdefault("voice_screen_stage", "idle")
    stage = st.session_state.voice_screen_stage

    head_l, head_r = st.columns([8, 1])
    with head_l:
        st.markdown(
            "<div style='color:#94A3B8;font-size:0.8rem;font-weight:700;"
            "letter-spacing:0.6px;padding-top:6px;'>"
            "SMARTCARE AI &nbsp;·&nbsp; VOICE ASSISTANT</div>",
            unsafe_allow_html=True,
        )
    with head_r:
        close_clicked = st.button("✕", key="vscreen_close", help="Close Voice Assistant")

    if close_clicked:
        _cancel_speech()
        st.session_state.voice_screen_open = False
        st.session_state.voice_screen_stage = "idle"
        st.session_state.pop("_vscreen_last_sig", None)
        st.rerun()

    # Single placeholder for the circle, created once and reused for every
    # later state change in this same run (processing/thinking/speaking
    # below) — reusing one placeholder instead of drawing a second circle
    # further down is what actually makes it look like ONE indicator
    # changing state, rather than two circles stacking on the page.
    status = st.empty()
    with status:
        _voice_circle(stage)

    with st.container(key="ipcms_vscreen_controls"):
        _, c1, c2, c3, _ = st.columns([2.4, 1, 1, 1, 2.4])
        with c1:
            listening = stage == "listening"
            start_clicked = st.button(
                "⏹ Stop" if listening else "🎤 Start", key="vscreen_start",
                help="Stop listening" if listening else "Start listening",
                disabled=stage in ("processing", "thinking", "speaking"),
                width="stretch",
            )
        with c2:
            stop_clicked = st.button(
                "■ Stop", key="vscreen_stop",
                help="Cancel and return to idle", width="stretch",
            )
        with c3:
            mute_clicked = st.button(
                "🔇 Mute", key="vscreen_mute",
                help="Silence the current response", width="stretch",
            )

    if mute_clicked:
        # Silences audio only — does NOT reset the stage, matching "Mute"
        # being a distinct control from "Stop" per the person's request.
        _cancel_speech()

    if stop_clicked:
        # Stops everything currently happening (recording, thinking, or
        # speaking) and returns to idle — a full cancel, unlike Mute above.
        _cancel_speech()
        st.session_state.voice_screen_stage = "idle"
        st.session_state.pop("_vscreen_last_sig", None)
        st.rerun()

    if start_clicked:
        st.session_state.voice_screen_stage = "idle" if listening else "listening"
        st.rerun()

    # No conversation transcript / message history shown here — this screen
    # is state-only (the circle + LISTENING/PROCESSING/THINKING/SPEAKING
    # label), per explicit request. The full conversation is still saved to
    # chat_history and visible on the normal chat page after closing this
    # screen — nothing is lost, it's just not echoed here.

    # Its own placeholder, separate from `status` above — cleared with
    # .empty() the moment a usable recording is captured, so the browser's
    # audio-recorder box actually disappears once listening ends instead of
    # lingering on screen through PROCESSING/THINKING/SPEAKING (confirmed
    # bug: once an element is drawn in a Streamlit run it stays in the DOM
    # for the rest of that run unless something explicitly clears it —
    # simply moving past `if stage != "listening"` was NOT enough).
    recorder_slot = st.empty()
    if stage != "listening":
        return

    with recorder_slot:
        with st.container(key="ipcms_vscreen_recorder"):
            st.caption("Recording — tap the mic below once, speak, then tap it again to send.")
            audio = st.audio_input("Recording", key="vscreen_audio", label_visibility="collapsed")
    if audio is None:
        return
    sig = f"{getattr(audio, 'name', 'clip')}:{len(audio.getvalue())}"
    if st.session_state.get("_vscreen_last_sig") == sig:
        return
    st.session_state["_vscreen_last_sig"] = sig
    recorder_slot.empty()  # the recorder box itself — gone as of right now

    # `status` (created above) is reused for every stage update below —
    # Streamlit streams elements to the browser as the script runs (not
    # only once the whole run finishes), so updating that one placeholder
    # genuinely shows LISTENING -> PROCESSING -> THINKING -> SPEAKING in
    # real time in the same spot on screen.

    # ---- PROCESSING: speech -> text ----
    st.session_state.voice_screen_stage = "processing"
    with status:
        _voice_circle("processing")
    try:
        audio.seek(0)
        text, _lang = _transcribe(audio.read())
    except Exception as e:  # noqa: BLE001
        st.session_state.voice_screen_stage = "idle"
        with status:
            _voice_circle("error")
        st.error(f"Couldn't transcribe that clip: {e}")
        return
    if not text:
        st.session_state.voice_screen_stage = "idle"
        with status:
            _voice_circle("error")
        st.warning("Didn't catch any speech in that clip — please try again.")
        return

    st.session_state.chat_history.append({"role": "user", "content": text})
    _save_message(user["id"], "user", text)

    # ---- THINKING: existing tool-calling / RAG pipeline, unchanged ----
    st.session_state.voice_screen_stage = "thinking"
    with status:
        _voice_circle("thinking")
    from ai.smartcare_agent import run_agent
    recent = _augment_with_ocr_context(st.session_state.chat_history[-10:])
    answer, signals = run_agent(user, recent)
    st.session_state.chat_history.append({"role": "assistant", "content": answer})
    _save_message(user["id"], "assistant", answer)

    if signals.get("start_booking"):
        # Booking is a deterministic, click-confirmed wizard that reuses the
        # exact same appointment tool/DB logic as typed chat — it needs
        # visible buttons/selects (doctor picker, date, time slots), which
        # a hands-free voice screen can't speak through. Rather than
        # silently stacking the click wizard underneath the voice circle
        # (the earlier bug — both rendered on the same page at once), hand
        # off cleanly here: say so out loud, then close the voice screen so
        # the wizard opens by itself on the normal chat page, exactly where
        # it already works.
        handoff = (
            "I've opened the booking assistant for you — pick a specialty, "
            "doctor, date and time on the screen to finish booking."
        )
        st.session_state.voice_screen_stage = "idle"
        with status:
            _voice_circle("speaking")
        _auto_speak(handoff)
        st.session_state.show_booking_wizard = True
        st.session_state.voice_screen_open = False
        st.session_state.pop("_vscreen_last_sig", None)
        st.rerun()
        return

    # ---- SPEAKING: TTS, Markdown converted to natural speech first ----
    st.session_state.voice_screen_stage = "speaking"
    with status:
        _voice_circle("speaking")
    _auto_speak(answer)

    st.session_state.voice_screen_stage = "idle"
    st.session_state.pop("_vscreen_last_sig", None)


def render(user):
    st.session_state.setdefault("voice_screen_open", False)

    if not settings.llm_configured:
        with panel():
            brand_header(
                "SmartCare AI",
                "Ask about appointments, vitals, prescriptions, or clinic stats.",
            )
        st.warning(
            "SmartCare AI isn't configured yet — add your GROQ_API_KEY to the .env file "
            "to enable it."
        )
        return

    _ensure_history_for_current_user(user)

    # The Voice Assistant is its own dedicated screen (see
    # _inject_voice_fullpage_css) — checked here, before the normal header
    # panel/suggestion chips/message list are drawn at all, so nothing from
    # the regular chat page renders above or around it. It owns the whole
    # interaction until closed via ✕ (or handed off to the booking wizard
    # below, which clears this flag in the same step it opens the wizard).
    if st.session_state.get("voice_screen_open"):
        _voice_assistant_screen(user)
        return

    with panel():
        head_col, toggle_col, clear_col = st.columns([6, 2, 1])
        with head_col:
            brand_header(
                "SmartCare AI",
                "Ask about appointments, vitals, prescriptions, or clinic stats — "
                "every answer comes from real data, never a guess. Speak or type in any "
                "language — English, हिंदी, తెలుగు, தமிழ், and more — SmartCare AI replies "
                "in that same language. Tap + to attach a medicine photo, prescription, "
                "or report and ask questions about it too.",
            )
        with toggle_col:
            st.session_state.setdefault("voice_auto_read", False)
            st.toggle("🔊 Auto-read replies", key="voice_auto_read", help="Speak every new reply aloud automatically")
        with clear_col:
            if st.button("🗑️", key="chat_clear", help="Clear this conversation", type="secondary"):
                _clear_history(user["id"])
                st.session_state.pop("ocr_context", None)
                st.rerun()

    if not st.session_state.chat_history:
        st.caption("Try asking:")
        chips = SUGGESTIONS.get(user["role"], SUGGESTIONS["patient"])
        cols = st.columns(len(chips))
        for col, text in zip(cols, chips):
            with col:
                if st.button(text, key=f"suggest_{text}", width="stretch", type="secondary"):
                    st.session_state["_pending_prompt"] = text
                    st.rerun()

    with panel():
        for i, msg in enumerate(st.session_state.chat_history):
            with st.chat_message(msg["role"]):
                content = msg["content"]
                # OCR-result messages embed a real <details>/<summary>
                # "Raw text extracted by OCR" section (see
                # _raw_ocr_section) — st.write() alone won't render or
                # collapse raw HTML (unsafe_allow_html defaults off), so
                # those specific messages need st.markdown with it enabled.
                # Detected by the "📎" prefix _process_ocr_upload always
                # uses for OCR messages; the raw OCR text inside is already
                # HTML-escaped at write time, so this stays safe even
                # though the flag is on for these messages.
                if content.startswith("📎") and "<details>" in content:
                    st.markdown(content, unsafe_allow_html=True)
                else:
                    st.write(content)
                if msg["role"] == "assistant":
                    is_last = i == len(st.session_state.chat_history) - 1
                    rc1, rc2 = st.columns([1, 1])
                    with rc1:
                        label = "🔁 Speak Again" if is_last else "🔊 Read aloud"
                        _read_aloud_button(content, key=f"speak_{i}", label=label)
                    with rc2:
                        if is_last:
                            _stop_speaking_button(key=f"stop_{i}")

        _ocr_context_banner()

        # Rendered HERE — right after the messages, next to the latest reply
        # that announced it — not above the whole page where it used to sit.
        # Only reachable once voice_screen_open is False (see the early
        # return above), so this can never render underneath the voice
        # screen at the same time — the voice pipeline explicitly clears
        # voice_screen_open in the same step it sets this flag (see the
        # "start_booking" handoff in _voice_assistant_screen).
        if user["role"] == "patient" and st.session_state.get("show_booking_wizard"):
            from ai.booking_flow import render as render_booking_wizard
            render_booking_wizard(user)

        # ---- Composed input bar: "+ | Type your message... | 🔵〜 | ⬆ " ----
        # Rebuilt this round to actually put the Voice Assistant button
        # beside the send button, inside one row — the CSS overlay tried in
        # earlier rounds (guessing a pixel position on top of the native,
        # opaque st.chat_input bar) visibly failed twice; st.chat_input
        # renders in its own fixed bottom-docked container outside the
        # normal page flow, so nothing placed in normal flow can ever truly
        # share its row, no matter how it's styled. This replaces
        # st.chat_input entirely with ordinary Streamlit widgets
        # (st.popover for "+", st.text_input, two st.button) laid out in
        # one st.columns row inside one bordered container — real layout
        # primitives I fully control, not a guess about an opaque widget's
        # internal DOM.
        # Known, honest tradeoff: st.chat_input has built-in "press Enter
        # to submit and clear" behavior; a plain st.text_input does not
        # expose a distinct "Enter was pressed" signal separate from
        # "value changed" (losing focus triggers the exact same rerun) —
        # so there is no reliable way to treat Enter as submit without
        # also treating an accidental blur (e.g. tabbing to the ➕ button
        # mid-sentence) as submit too. Rather than ship that, sending is
        # gated strictly on clicking the ⬆ button below. Enter-to-send is
        # a real, deliberate loss versus st.chat_input, traded for exact
        # button placement — not an oversight.
        _ocr_disabled_notice()
        st.session_state.setdefault("chat_text_nonce", 0)
        with st.container(key="ipcms_composed_input"):
            c_plus, c_text, c_voice, c_send = st.columns([0.7, 7.6, 0.85, 0.85], vertical_alignment="center")
            with c_plus:
                with st.popover("＋", help="Attach a medicine photo, prescription, or report"):
                    uploaded = st.file_uploader(
                        "Attach a file", type=_ACCEPTED_OCR_TYPES,
                        key="ipcms_file_uploader", label_visibility="collapsed",
                    )
                    if uploaded is not None:
                        sig = f"{uploaded.name}:{len(uploaded.getvalue())}"
                        if st.session_state.get("_last_upload_sig") != sig:
                            st.session_state["_last_upload_sig"] = sig
                            _process_ocr_upload(user, uploaded)
                            st.rerun()
            with c_text:
                text_val = st.text_input(
                    "Message", key=f"chat_text_{st.session_state.chat_text_nonce}",
                    placeholder="Type your message...", label_visibility="collapsed",
                )
            with c_voice:
                if st.button("🎤", key="voice_screen_toggle", help="Open Voice Assistant"):
                    st.session_state.voice_screen_open = True
                    st.session_state.voice_screen_stage = "idle"
                    st.rerun()
            with c_send:
                send_clicked = st.button("➤", key="chat_send_btn", type="primary", help="Send")

        prompt = None
        # Deliberately gated on send_clicked ONLY, not "text_val is
        # non-empty" — text_input reruns on blur as well as Enter, with no
        # way to tell them apart from the returned value alone; treating
        # any non-empty value as "send" would fire on simply tabbing away
        # after typing a single character. Real bug caught and fixed before
        # it shipped: an earlier version of this condition did exactly
        # that. The Enter-to-submit convenience of st.chat_input is the one
        # real trade-off of this rebuild (see the comment above) — typing
        # and pressing the ⬆ button is the reliable way to send here.
        if send_clicked and text_val.strip():
            prompt = text_val.strip()
            st.session_state.chat_text_nonce += 1  # rotates the widget key so the box clears next render

        final_prompt = prompt or st.session_state.pop("_pending_prompt", None)
        if final_prompt:
            with st.chat_message("user"):
                st.write(final_prompt)
            with st.chat_message("assistant"):
                with st.spinner("Thinking..."):
                    st.session_state.chat_history.append({"role": "user", "content": final_prompt})
                    _save_message(user["id"], "user", final_prompt)
                    from ai.smartcare_agent import run_agent
                    recent = _augment_with_ocr_context(st.session_state.chat_history[-10:])
                    answer, signals = run_agent(user, recent)
                # Streamed OUTSIDE the spinner — the answer is already fully
                # computed at this point, this is a purely cosmetic reveal so
                # the reply feels live instead of appearing all at once.
                st.write_stream(_stream_words(answer))
            st.session_state.chat_history.append({"role": "assistant", "content": answer})
            _save_message(user["id"], "assistant", answer)
            if st.session_state.get("voice_auto_read"):
                _auto_speak(answer)
            if signals.get("start_booking"):
                st.session_state.show_booking_wizard = True
            st.rerun()
