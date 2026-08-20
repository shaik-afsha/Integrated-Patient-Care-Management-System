"""Registration, login, and the user_to_dict() helper used everywhere."""
from core.database import session_scope
from core.security import hash_password, validate_password, verify_password
from models.models import ROLE_PATIENT, User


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
    """Returns a plain dict on success, or None on failure. Never raises."""
    try:
        with session_scope() as session:
            user = (
                session.query(User)
                .filter(User.email == email.strip().lower())
                .first()
            )
            if not user or not user.is_active:
                return None
            if not verify_password(password, user.password_hash):
                return None
            return user_to_dict(user)
    except Exception:
        return None
