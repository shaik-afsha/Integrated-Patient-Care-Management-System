"""Central configuration. All secrets are read from .env — never hardcoded."""
import os
from functools import lru_cache
from urllib.parse import quote_plus

from dotenv import load_dotenv

load_dotenv()


class Settings:
    def __init__(self) -> None:
        # ---- Database (MySQL) ----
        self.db_host = os.getenv("DB_HOST", "localhost")
        self.db_port = os.getenv("DB_PORT", "3306")
        self.db_name = os.getenv("DB_NAME", "patient_care_db")
        self.db_user = os.getenv("DB_USER", "root")
        self.db_password = os.getenv("DB_PASSWORD", "")

        # ---- LLM (Groq via LangChain) ----
        self.groq_api_key = os.getenv("GROQ_API_KEY", "")
        self.groq_model = os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile")
        self.llm_temperature = float(os.getenv("LLM_TEMPERATURE", "0.5"))

        # ---- Bootstrap admin (created by seed_data.py) ----
        self.admin_name = os.getenv("ADMIN_NAME", "System Administrator")
        self.admin_email = os.getenv("ADMIN_EMAIL", "admin@pcms-hs.local")
        # Shown in the doctor-credential email's footer as the support
        # contact (Milestone 4) — separate from admin_email above, which is
        # used elsewhere for internal/system-error contexts.
        self.support_email = os.getenv("SUPPORT_EMAIL", "pcms.healthcare@gmail.com").strip()
        self.admin_password = os.getenv("ADMIN_PASSWORD", "Admin@123")

        # ---- App ----
        self.app_name = os.getenv(
            "APP_NAME", "PCMS-HS — Patient Care Management System - Healthcare Services"
        )
        # Shown as the "Portal address" link in the doctor-credential email
        # (Milestone 4) so a new doctor has a direct link to sign in with,
        # not just a username/password with nowhere to type them.
        self.app_url = os.getenv("APP_URL", "http://localhost:8501").strip()

        # ---- SMTP (Milestone 4: doctor credential emails) ----
        # FROM = this application's own sender mailbox (configured here).
        # TO   = the doctor's email, entered by the admin at account-creation
        # time — never configured here, always per-recipient at send time.
        self.smtp_host = os.getenv("SMTP_HOST", "").strip()
        self.smtp_port = int((os.getenv("SMTP_PORT", "587") or "587").strip())
        self.smtp_username = os.getenv("SMTP_USERNAME", "").strip()
        # Google displays App Passwords as "abcd efgh ijkl mnop" for readability,
        # but the real password has no spaces — pasted-as-shown is a very common
        # cause of an auth failure that looks like "everything is right".
        self.smtp_password = os.getenv("SMTP_PASSWORD", "").strip().replace(" ", "")
        self.smtp_from_email = os.getenv("SMTP_FROM_EMAIL", self.smtp_username).strip()
        self.smtp_from_name = os.getenv("SMTP_FROM_NAME", "PCMS-HS Admin").strip()
        self.smtp_use_tls = os.getenv("SMTP_USE_TLS", "true").strip().lower() != "false"

    @property
    def database_url(self) -> str:
        """Builds the SQLAlchemy connection string for MySQL (via PyMySQL)."""
        user = quote_plus(self.db_user)
        password = quote_plus(self.db_password)
        return (
            f"mysql+pymysql://{user}:{password}"
            f"@{self.db_host}:{self.db_port}/{self.db_name}?charset=utf8mb4"
        )

    @property
    def llm_configured(self) -> bool:
        return bool(self.groq_api_key)

    @property
    def smtp_configured(self) -> bool:
        return bool(self.smtp_host and self.smtp_username and self.smtp_password and self.smtp_from_email)


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
