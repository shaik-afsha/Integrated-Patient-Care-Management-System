"""SMTP email sending (Milestone 4) — currently used for exactly one thing:
emailing a newly-created doctor their login credentials.

Two distinct email identities, kept deliberately separate throughout this
file:
  FROM = settings.smtp_from_email  — this application's own sender mailbox,
         configured once in .env, never per-recipient.
  TO   = the doctor's email address, entered by the admin at account-creation
         time — never configured here.

Uses only the Python standard library (smtplib + email.mime) — no extra
dependency needed for outbound mail. Never raises out to the caller: every
public function returns (ok: bool, message: str) so a misconfigured or
unreachable SMTP server degrades to a clear on-screen message in the Admin
Console rather than a crash, and no password/secret is ever included in an
error message shown to the person clicking the button.
"""
import logging
import re
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

from core.config import settings
from core.theme import COLORS

log = logging.getLogger("smartcare.email")


def _doctor_display_name(doctor_name: str) -> str:
    """Formats 'Welcome aboard, Dr. X' without ever producing 'Dr. Dr. X' —
    the admin's Full name field might already include the "Dr." prefix, or
    might not; this normalizes either case to exactly one "Dr."."""
    name = str(doctor_name).strip()
    if re.match(r"^dr\.?\s+", name, re.IGNORECASE):
        name = re.sub(r"^dr\.?\s+", "", name, flags=re.IGNORECASE)
    return f"Dr. {name}"


def _credential_email_html(doctor_name, email, username, temp_password, specialty, experience, fee):
    """A self-contained HTML credential card — no external images/CSS, so it
    renders consistently across every email client (deliberately no
    JavaScript — most email clients block it). Every value is HTML-escaped
    before interpolation: an admin can type any password/name they like
    (including '<', '>', '&'), and it must still render as plain text
    inside the email rather than being interpreted as HTML.

    Section order matches the required structure exactly: header (icon +
    name + tagline + ACCOUNT NOTICE) -> welcome body -> YOUR LOGIN
    CREDENTIALS (with a real "Sign in to PCMS-HS" button, not just a bare
    link) -> YOUR PROFILE (role/department/experience/fee — all real values
    passed in from the account just created, nothing invented) -> FIRST
    THREE STEPS -> CONFIDENTIAL warning -> footer with contact + copyright."""
    import html as _html
    display_name = _html.escape(_doctor_display_name(doctor_name))
    username = _html.escape(str(username))
    temp_password = _html.escape(str(temp_password))
    specialty = _html.escape(str(specialty))
    portal_url = _html.escape(str(settings.app_url))
    support_email = _html.escape(str(settings.support_email))
    return f"""
    <div style="font-family:Segoe UI,Arial,sans-serif;max-width:560px;margin:0 auto;
                background:{COLORS.bg};padding:24px;">
      <div style="background:{COLORS.surface};border-radius:12px;overflow:hidden;
                  border:1px solid {COLORS.border};">
        <div style="background:linear-gradient(135deg,{COLORS.primary},{COLORS.primary_dark});padding:20px 28px;
                    display:flex;justify-content:space-between;align-items:center;">
          <div>
            <div style="color:{COLORS.surface};font-size:1.4rem;font-weight:800;">🩺 PCMS-HS</div>
            <div style="color:{COLORS.on_primary_muted};font-size:0.8rem;">Patient Care Management System - Healthcare Services</div>
          </div>
          <div style="color:{COLORS.on_primary_muted};font-size:0.72rem;font-weight:700;letter-spacing:1px;">ACCOUNT NOTICE</div>
        </div>
        <div style="padding:26px 28px;">
          <h2 style="color:{COLORS.text};font-size:1.2rem;margin:0 0 6px;">Welcome aboard, {display_name}</h2>
          <p style="color:{COLORS.text_body};font-size:0.92rem;margin:0 0 20px;">
            An administrator has created your clinician account on PCMS-HS. You can now
            sign in to manage your schedule, review your patients' records, and issue
            e-prescriptions. Your sign-in details are below.
          </p>

          <div style="color:{COLORS.text};font-weight:700;font-size:0.78rem;letter-spacing:0.6px;
                      margin-bottom:8px;">YOUR LOGIN CREDENTIALS</div>
          <table style="width:100%;border-collapse:collapse;font-size:0.92rem;margin-bottom:16px;">
            <tr>
              <td style="padding:10px 12px;background:{COLORS.surface_muted};border:1px solid {COLORS.border};
                         color:{COLORS.text_muted};font-weight:600;width:40%;">Username (email)</td>
              <td style="padding:10px 12px;border:1px solid {COLORS.border};color:{COLORS.text};">{username}</td>
            </tr>
            <tr>
              <td style="padding:10px 12px;background:{COLORS.surface_muted};border:1px solid {COLORS.border};
                         color:{COLORS.text_muted};font-weight:600;">Temporary password</td>
              <td style="padding:10px 12px;border:1px solid {COLORS.border};color:{COLORS.text};
                         font-family:monospace;">{temp_password}</td>
            </tr>
            <tr>
              <td style="padding:10px 12px;background:{COLORS.surface_muted};border:1px solid {COLORS.border};
                         color:{COLORS.text_muted};font-weight:600;">Portal address</td>
              <td style="padding:10px 12px;border:1px solid {COLORS.border};">
                <a href="{portal_url}" style="color:{COLORS.primary};">{portal_url}</a>
              </td>
            </tr>
          </table>
          <div style="text-align:center;margin-bottom:22px;">
            <a href="{portal_url}"
               style="display:inline-block;background:linear-gradient(135deg,{COLORS.primary},{COLORS.primary_dark});
                      color:{COLORS.surface};text-decoration:none;font-weight:700;font-size:0.9rem;
                      padding:12px 32px;border-radius:8px;">
              Sign in to PCMS-HS
            </a>
          </div>

          <div style="color:{COLORS.text};font-weight:700;font-size:0.78rem;letter-spacing:0.6px;
                      margin-bottom:8px;">YOUR PROFILE</div>
          <table style="width:100%;border-collapse:collapse;font-size:0.92rem;margin-bottom:22px;">
            <tr>
              <td style="padding:8px 12px;color:{COLORS.text_muted};width:40%;">Role</td>
              <td style="padding:8px 12px;color:{COLORS.text};font-weight:600;">Consulting Doctor</td>
            </tr>
            <tr>
              <td style="padding:8px 12px;color:{COLORS.text_muted};">Department</td>
              <td style="padding:8px 12px;color:{COLORS.text};font-weight:600;">{specialty}</td>
            </tr>
            <tr>
              <td style="padding:8px 12px;color:{COLORS.text_muted};">Experience on record</td>
              <td style="padding:8px 12px;color:{COLORS.text};font-weight:600;">{experience} years</td>
            </tr>
            <tr>
              <td style="padding:8px 12px;color:{COLORS.text_muted};">Consultation fee</td>
              <td style="padding:8px 12px;color:{COLORS.text};font-weight:600;">₹{fee}</td>
            </tr>
          </table>

          <div style="color:{COLORS.text};font-weight:700;font-size:0.78rem;letter-spacing:0.6px;
                      margin-bottom:10px;">FIRST THREE STEPS</div>
          <ol style="color:{COLORS.slate};font-size:0.9rem;line-height:1.9;margin:0 0 22px;padding-left:20px;">
            <li>Sign in with the credentials above and change your temporary password.</li>
            <li>Ask your administrator to set your weekly clinic hours so patients can book you.</li>
            <li>Open the Doctor Portal to see your schedule, patients, and prescriptions.</li>
          </ol>

          <div style="background:{COLORS.warning_bg};border:1px solid {COLORS.warning_border};border-radius:8px;
                      padding:14px 16px;">
            <div style="color:{COLORS.warning_text};font-weight:700;font-size:0.85rem;margin-bottom:6px;">
              ⚠ Confidential — do not share
            </div>
            <div style="color:{COLORS.warning_text};font-size:0.85rem;line-height:1.6;">
              This message contains confidential login credentials issued to you
              personally. Do not forward it, share the password with colleagues or
              patients, or store it in a shared document. PCMS-HS staff will never
              ask you for your password by email, phone or message. Change this
              temporary password after your first sign-in. If you received this
              email in error, please delete it immediately and notify the
              administrator.
            </div>
          </div>
        </div>
        <div style="background:{COLORS.surface_muted};padding:14px 28px;border-top:1px solid {COLORS.border};
                    color:{COLORS.text_faint};font-size:0.75rem;line-height:1.6;">
          This is an automated message from PCMS-HS.<br>
          Need help? Reply to this email or contact: {support_email}<br><br>
          © 2026 Patient Care Management System - Healthcare Services (PCMS-HS). All rights reserved.
        </div>
      </div>
    </div>
    """


def send_doctor_credentials(doctor_name, email, username, temp_password,
                             specialty="", experience=0, fee=0):
    """Sends the credential email. Returns (ok, message) — message is always
    safe to show directly in the Admin UI (never contains the SMTP password
    or a raw exception/stack trace). specialty/experience/fee are the real
    values from the account just created (see admin_portal.py's call site) —
    shown in the email's PROFILE section; nothing here is invented."""
    if not settings.smtp_configured:
        return False, (
            "Email wasn't sent — SMTP isn't configured yet. Set SMTP_HOST, SMTP_USERNAME, "
            "SMTP_PASSWORD and SMTP_FROM_EMAIL in .env, then try again from here "
            "(the account itself was already created)."
        )
    if not email or "@" not in email:
        return False, "Unable to send email — that doesn't look like a valid email address."

    display_name = _doctor_display_name(doctor_name)
    msg = MIMEMultipart("alternative")
    msg["Subject"] = "PCMS-HS Doctor Account Created — Login Credentials"
    msg["From"] = f"{settings.smtp_from_name} <{settings.smtp_from_email}>"
    msg["To"] = email

    plain = (
        f"PCMS-HS - Patient Care Management System - Healthcare Services\n\n"
        f"Welcome aboard, {display_name}\n\n"
        f"An administrator has created your clinician account on PCMS-HS. You can now "
        f"sign in to manage your schedule, review your patients' records and issue "
        f"e-prescriptions.\n\n"
        f"YOUR LOGIN CREDENTIALS\n"
        f"Username (email): {username}\n"
        f"Temporary password: {temp_password}\n"
        f"Portal address: {settings.app_url}\n\n"
        f"YOUR PROFILE\n"
        f"Role: Consulting Doctor\n"
        f"Department: {specialty}\n"
        f"Experience on record: {experience} years\n"
        f"Consultation fee: Rs.{fee}\n\n"
        f"FIRST THREE STEPS\n"
        f"1. Sign in with the credentials above and change your temporary password.\n"
        f"2. Ask your administrator to set your weekly clinic hours so patients can book you.\n"
        f"3. Open the Doctor Portal to see your schedule, patients, and prescriptions.\n\n"
        f"CONFIDENTIAL - DO NOT SHARE\n"
        f"This message contains confidential login credentials issued to you "
        f"personally. Do not forward it, share the password with colleagues or "
        f"patients, or store it in a shared document. PCMS-HS staff will never ask "
        f"you for your password by email, phone or message. Change this temporary "
        f"password after your first sign-in. If you received this email in error, "
        f"please delete it immediately and notify the administrator.\n\n"
        f"This is an automated message from PCMS-HS. Need help? Reply to this email "
        f"or contact: {settings.support_email}\n"
        f"(c) 2026 Patient Care Management System - Healthcare Services (PCMS-HS). "
        f"All rights reserved.\n"
    )
    msg.attach(MIMEText(plain, "plain"))
    msg.attach(MIMEText(
        _credential_email_html(doctor_name, email, username, temp_password, specialty, experience, fee),
        "html",
    ))

    try:
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15) as server:
            if settings.smtp_use_tls:
                server.starttls()
            server.login(settings.smtp_username, settings.smtp_password)
            server.sendmail(settings.smtp_from_email, [email], msg.as_string())
        return True, f"Login credentials sent successfully to {email}."
    except smtplib.SMTPAuthenticationError as exc:
        log.exception("SMTP authentication failed")
        try:
            server_said = exc.smtp_error.decode("utf-8", errors="replace")
        except Exception:
            server_said = str(exc.smtp_error)
        return False, (
            "Unable to send email — SMTP authentication failed. Gmail said: "
            f"\"{server_said.strip()}\" — this is almost always one of: (1) the app "
            "wasn't restarted after editing .env (Streamlit caches settings at "
            "startup — stop with Ctrl+C and run `streamlit run app.py` again, a "
            "browser refresh alone does NOT reload .env), (2) SMTP_PASSWORD isn't a "
            "16-character Gmail App Password (a normal account password will always "
            "be rejected), (3) a stray space/quote character got included when "
            "pasting into .env, or (4) this is a Workspace/organization Gmail "
            "account where an admin has disabled SMTP access — a personal "
            "@gmail.com account avoids that."
        )
    except (smtplib.SMTPException, OSError, TimeoutError):
        log.exception("SMTP send failed for %s", email)
        return False, (
            "Unable to send email. Please verify SMTP configuration and the recipient "
            "email, then try again."
        )
    except Exception:
        log.exception("Unexpected error sending credential email to %s", email)
        return False, "Unable to send email due to an unexpected error. Please try again."
