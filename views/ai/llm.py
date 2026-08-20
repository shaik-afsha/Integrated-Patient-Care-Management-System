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
    )
