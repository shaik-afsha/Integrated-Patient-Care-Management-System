"""Thin wrapper around the Groq chat model via LangChain."""
from core.config import settings


def get_llm():
    """Returns a configured ChatGroq instance, or None if no API key is set."""
    if not settings.llm_configured:
        return None
    from langchain_groq import ChatGroq
    return ChatGroq(
        api_key=settings.groq_api_key,
        model=settings.groq_model,
        temperature=settings.llm_temperature,
        # No timeout by default (confirmed by checking ChatGroq's actual
        # Pydantic field, not guessed: `request_timeout`, aliased as
        # `timeout`, defaults to None = unbounded) — a real reliability
        # gap: a Groq outage or network hang would leave a Streamlit
        # session stuck waiting indefinitely with no visible error,
        # unlike the SMTP client elsewhere in this app, which already has
        # an explicit timeout. 30s comfortably covers a normal chat
        # response (including one that ends up calling a tool) without
        # leaving a hung request unbounded.
        timeout=30,
    )
