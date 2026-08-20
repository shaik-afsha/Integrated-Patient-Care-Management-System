"""Run this once from a terminal BEFORE demoing/submitting, to find out
definitively whether OCR is actually ready on this machine — instead of
guessing from an error message in the chat UI.

    python check_ocr_setup.py

What it does, step by step, printing a clear PASS/FAIL for each:
  1. Is the `paddleocr` package importable at all?
  2. Can the OCR engine actually be constructed (this is also where, on
     the very FIRST run ever, PaddleOCR downloads its detection/
     recognition/text-line-orientation models — a few hundred MB, once —
     so this step needs a working internet connection and may take a
     minute or two the first time; every run after that is fast, from
     the local cache)?
  3. Does it produce real text on a real, generated test image?

If every step passes here, OCR in the actual app will work — this
exercises the exact same `services/ocr_service.py` code path the chatbot
uses, not a simulation.
"""
import sys


def main():
    print("1) Checking `paddleocr` is installed...")
    try:
        import paddleocr  # noqa: F401
    except ImportError as e:
        print(f"   FAIL — paddleocr isn't installed: {e}")
        print("   Fix: pip install -r requirements.txt")
        sys.exit(1)
    print("   PASS")

    print("\n2) Building the OCR engine (downloads models on first run — "
          "this needs internet access and may take a minute)...")
    try:
        from services.ocr_service import _get_engine
        engine = _get_engine()
    except Exception as e:  # noqa: BLE001
        print(f"   FAIL — {e}")
        msg = str(e).lower()
        if any(h in msg for h in ("model hoster", "connectivity", "download", "huggingface", "modelscope", "aistudio", "bcebos")):
            print(
                "   This is a network/model-download problem, NOT a bug in the code — "
                "PaddleOCR couldn't reach HuggingFace/ModelScope/BOS to download its models. "
                "Check this machine's internet access (and any firewall/proxy) and try again."
            )
        sys.exit(1)
    print("   PASS — engine built:", type(engine).__name__)

    print("\n3) Running OCR on a generated test image...")
    try:
        import numpy as np
        from PIL import Image, ImageDraw
        from services.ocr_service import _ocr_image_array

        img = Image.new("RGB", (500, 120), "white")
        d = ImageDraw.Draw(img)
        d.text((15, 40), "PARACETAMOL 500 MG", fill="black")
        lines = _ocr_image_array(np.array(img))
    except Exception as e:  # noqa: BLE001
        print(f"   FAIL — {e}")
        sys.exit(1)

    if not lines:
        print("   FAIL — the engine ran with no error, but read zero text from a "
              "plain test image. Something about the parsing/result-shape handling "
              "may be off for the installed paddleocr version — worth checking the "
              "installed version with `pip show paddleocr`.")
        sys.exit(1)

    print(f"   PASS — read back: {lines}")
    print("\nAll checks passed — OCR is ready. Uploads in the chatbot should work.")


if __name__ == "__main__":
    main()
