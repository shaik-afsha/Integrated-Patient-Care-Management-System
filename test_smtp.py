"""Standalone SMTP connection test — run this directly to check your .env
SMTP settings WITHOUT going through Streamlit at all. This exists because
the #1 real-world cause of "authentication failed even though everything is
right" is that Streamlit's settings are loaded ONCE when the app starts
(core/config.py uses @lru_cache) — editing .env while the app is already
running does nothing until you fully stop (Ctrl+C) and restart it. This
script re-reads .env fresh every time you run it, so it's the fastest way
to check your actual credentials in isolation.

Run with:  python test_smtp.py
"""
import smtplib
import sys

import os
from dotenv import load_dotenv

load_dotenv(override=True)  # force a fresh read of .env, ignoring any cached process env


def main():
    host = os.getenv("SMTP_HOST", "").strip()
    port = int((os.getenv("SMTP_PORT", "587") or "587").strip())
    username = os.getenv("SMTP_USERNAME", "").strip()
    password = os.getenv("SMTP_PASSWORD", "").strip().replace(" ", "")
    from_email = os.getenv("SMTP_FROM_EMAIL", username).strip()
    use_tls = os.getenv("SMTP_USE_TLS", "true").strip().lower() != "false"

    print("Read from .env just now:")
    print(f"  SMTP_HOST      = {host!r}")
    print(f"  SMTP_PORT      = {port!r}")
    print(f"  SMTP_USERNAME  = {username!r}")
    print(f"  SMTP_PASSWORD  = {'*' * len(password)} ({len(password)} characters, spaces removed)")
    print(f"  SMTP_FROM_EMAIL= {from_email!r}")
    print(f"  SMTP_USE_TLS   = {use_tls!r}")
    print()

    if not (host and username and password and from_email):
        print("STOP: one or more required values is empty. Fill in .env first.")
        sys.exit(1)

    if len(password) != 16 and "gmail.com" in host:
        print(f"WARNING: Gmail App Passwords are always exactly 16 characters — "
              f"yours is {len(password)}. Double-check you copied the whole thing "
              f"and didn't accidentally include quote characters.")
        print()

    print(f"Connecting to {host}:{port} ...")
    try:
        with smtplib.SMTP(host, port, timeout=15) as server:
            server.set_debuglevel(1)  # prints the raw SMTP conversation — helpful, no password shown in plain text (Gmail uses base64 AUTH)
            if use_tls:
                print("Starting TLS ...")
                server.starttls()
            print("Attempting login ...")
            server.login(username, password)
            print()
            print("SUCCESS — login worked. Your .env credentials are correct.")
            print("If the app still fails, the fix is: fully stop Streamlit (Ctrl+C) and run "
                  "`streamlit run app.py` again — it was using stale cached settings.")
    except smtplib.SMTPAuthenticationError as exc:
        print()
        print("FAILED — Gmail rejected the login. Gmail's own message was:")
        print(f"  {exc.smtp_code}: {exc.smtp_error.decode('utf-8', errors='replace')}")
        print()
        print("Most common real causes, in order of likelihood:")
        print("  1. This is a normal Gmail account password, not an App Password.")
        print("     Generate one at https://myaccount.google.com/apppasswords")
        print("     (requires 2-Step Verification to be ON for that account first).")
        print("  2. The App Password was regenerated/revoked since you saved it in .env —")
        print("     App Passwords can be revoked from the same page; generate a new one.")
        print("  3. This is a Workspace/organization Gmail account (e.g. a college or")
        print("     company domain) and the admin has disabled SMTP/IMAP access for it.")
        print("     Test with a personal @gmail.com account to rule this out.")
    except (smtplib.SMTPException, OSError, TimeoutError) as exc:
        print()
        print(f"FAILED — connection/protocol error: {exc}")
        print("Check SMTP_HOST/SMTP_PORT, and that your network allows outbound port 587")
        print("(some office/campus/college networks block it).")


if __name__ == "__main__":
    main()
