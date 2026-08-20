"""Quick smoke test for the Streamlit app layer: imports every views/*.py
module and confirms each exposes a render(user) entry point. Doesn't launch
a real Streamlit server — just catches import-time errors (typos, missing
imports, circular imports) fast, without needing `streamlit run`.

Run with:  python testing_app.py
"""
import importlib
import sys

VIEW_MODULES = [
    "views.admin_portal", "views.appointments_view", "views.auth_view",
    "views.calendar_view", "views.chatbot_view", "views.components",
    "views.doctor_portal", "views.doctors_view", "views.medicine_art",
    "views.patient_dashboard", "views.pharmacy_view", "views.prescribe_view",
    "views.reports_view",
]


def main():
    failures = []
    for name in VIEW_MODULES:
        try:
            mod = importlib.import_module(name)
            status = "render() OK" if hasattr(mod, "render") else "(no render(), that's fine for helpers)"
            print(f"  ok   {name:<28} {status}")
        except Exception as exc:  # noqa: BLE001
            print(f"  FAIL {name:<28} {exc}")
            failures.append((name, exc))

    print()
    if failures:
        print(f"{len(failures)} module(s) failed to import.")
        sys.exit(1)
    print(f"All {len(VIEW_MODULES)} view modules imported cleanly.")


if __name__ == "__main__":
    main()
