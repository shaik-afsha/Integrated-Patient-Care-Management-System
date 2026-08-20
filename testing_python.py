"""General environment sanity check: Python version, and which of the
optional dependencies this app degrades gracefully without are actually
installed right now. Doesn't touch the database or any app code — this is
purely "is my machine set up the way this project expects".

Run with:  python testing_python.py
"""
import importlib
import sys

REQUIRED = ["streamlit", "sqlalchemy", "pymysql", "bcrypt", "dotenv", "plotly", "pandas"]

OPTIONAL = {
    "reportlab": "PDF prescription generation",
    "qrcode": "QR codes embedded in PDF prescriptions",
    "PIL": "medicine photo upload/downscaling (package name: Pillow)",
    "pypdf": "PDF text extraction for uploaded medical reports",
    "pytesseract": "OCR for scanned/photo medical reports (also needs the Tesseract OCR engine on your OS)",
    "chromadb": "the optional health-knowledge semantic search",
    "sentence_transformers": "embeddings for the optional knowledge search",
    "groq": "SmartCare AI's voice-input transcription",
    "langchain_groq": "SmartCare AI's LLM connection",
}


def check(module_name: str) -> bool:
    try:
        importlib.import_module(module_name)
        return True
    except ImportError:
        return False


def main():
    print(f"Python {sys.version.split()[0]}")
    print(f"Recommended: 3.10+\n")

    print("Required packages:")
    missing_required = []
    for name in REQUIRED:
        ok = check(name)
        print(f"  {'ok  ' if ok else 'MISSING'} {name}")
        if not ok:
            missing_required.append(name)

    print("\nOptional packages (app runs fine without these, just with a feature disabled):")
    for name, purpose in OPTIONAL.items():
        ok = check(name)
        print(f"  {'ok  ' if ok else 'off '} {name:<22} — {purpose}")

    print()
    if missing_required:
        print(f"Missing required packages: {', '.join(missing_required)}")
        print("Run:  pip install -r requirements.txt")
        sys.exit(1)
    print("All required packages are installed.")


if __name__ == "__main__":
    main()
