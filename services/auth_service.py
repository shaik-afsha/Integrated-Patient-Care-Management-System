"""Registration, login, and the user_to_dict() helper used everywhere."""
import datetime as dt

from core.database import session_scope
from core.security import hash_password, validate_password, verify_password
from models.models import ROLE_PATIENT, User

MAX_FAILED_ATTEMPTS = 5
LOCKOUT_MINUTES = 15


def user_to_dict(user: User) -> dict:
    """Detach a User ORM object into a plain dict safe to store in st.session_state."""
    if user is None:
        return None
    return {
        "id": user.id,
        "full_name": user.full_name,
        "email": user.email,
        "role": user.role,
        "gender": user.gender,
        "phone": user.phone,
    }


def register_user(full_name, email, gender, phone, password):
    """Self-service registration. There is NO role parameter at all — this
    function can only ever create a PATIENT account. Doctor accounts are
    created exclusively by admin_service.create_doctor(), which requires an
    authenticated admin session. This is a structural guarantee, not a
    check: a patient has no code path that leads to a doctor or admin row."""

    ok, message = validate_password(password)
    if not ok:
        return False, message

    if not full_name or not email:
        return False, "Full name and email are required."

    email = email.strip().lower()

    with session_scope() as session:
        existing = session.query(User).filter(User.email == email).first()
        if existing:
            return False, "An account with this email already exists."

        user = User(
            full_name=full_name.strip(),
            email=email,
            password_hash=hash_password(password),
            role=ROLE_PATIENT,  # hard-coded: registration can NEVER create doctor/admin
            gender=gender,
            phone=phone,
            is_active=True,
        )
        session.add(user)

    return True, "Registration successful. You can now log in."


def login_user(email: str, password: str):
    """Returns (user_dict_or_None, lockout_message_or_None). Never raises.

    Real gap this fixes: previously allowed unlimited password attempts
    with zero throttling — a genuine brute-force risk on a healthcare app.
    After MAX_FAILED_ATTEMPTS consecutive wrong passwords, the account is
    temporarily locked for LOCKOUT_MINUTES; a successful login always
    resets the counter. The lockout message is only ever returned when
    the account IS genuinely locked — for a plain wrong password or an
    email that doesn't exist at all, this still returns (None, None) so
    the caller shows the same generic "Invalid email or password" either
    way, deliberately not revealing whether a given email is registered
    (a lockout message naming a specific wait time, shown only for a
    REAL locked account, is an acceptable, common trade-off — but a
    "such user doesn't exist" vs "wrong password" distinction is not)."""
    email = email.strip().lower()
    try:
        with session_scope() as session:
            user = session.query(User).filter(User.email == email).first()
            if not user or not user.is_active:
                return None, None

            now = dt.datetime.utcnow()
            if user.locked_until and user.locked_until > now:
                minutes_left = max(1, int((user.locked_until - now).total_seconds() // 60) + 1)
                return None, (
                    f"Too many failed attempts. Please try again in {minutes_left} "
                    f"minute{'s' if minutes_left != 1 else ''}."
                )

            if not verify_password(password, user.password_hash):
                user.failed_login_attempts = (user.failed_login_attempts or 0) + 1
                if user.failed_login_attempts >= MAX_FAILED_ATTEMPTS:
                    user.locked_until = now + dt.timedelta(minutes=LOCKOUT_MINUTES)
                    return None, (
                        f"Too many failed attempts. Please try again in {LOCKOUT_MINUTES} minutes."
                    )
                return None, None

            user.failed_login_attempts = 0
            user.locked_until = None
            return user_to_dict(user), None
    except Exception:
        return None, None
