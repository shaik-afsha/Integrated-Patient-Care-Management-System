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
        self.db_name = os.getenv("DB_NAME", "ipcms_plus_db")
        self.db_user = os.getenv("DB_USER", "root")
        self.db_password = os.getenv("DB_PASSWORD", "")

        # ---- LLM (Groq via LangChain) ----
        self.groq_api_key = os.getenv("GROQ_API_KEY", "")
        self.groq_model = os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile")
        self.llm_temperature = float(os.getenv("LLM_TEMPERATURE", "0.5"))

        # ---- Bootstrap admin (created by seed_data.py) ----
        self.admin_name = os.getenv("ADMIN_NAME", "System Administrator")
        self.admin_email = os.getenv("ADMIN_EMAIL", "admin@ipcms.local")
        self.admin_password = os.getenv("ADMIN_PASSWORD", "Admin@123")

        # ---- App ----
        self.app_name = os.getenv(
            "APP_NAME", "IPCMS+ — Integrated Patient Care Management System"
        )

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


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
