"""
utils/llm.py — Shared LLM factory so every agent uses the same model config.

Centralising this means changing the model or temperature is a one-line edit
in config/settings.py rather than hunting through every agent file.
"""

from typing import Optional
from langchain_groq import ChatGroq
from config.settings import GROQ_API_KEY, LLM_MODEL, LLM_TEMPERATURE
from utils.logger import get_logger

logger = get_logger(__name__)


def get_llm(temperature: Optional[float] = None) -> ChatGroq:
    """
    Return a configured ChatGroq instance.

    Args:
        temperature: Override the default temperature from settings if needed
                     (e.g. Synthesis Agent may want slightly higher creativity).
    """
    if not GROQ_API_KEY:
        raise EnvironmentError(
            "GROQ_API_KEY is not set. Add it to your .env file."
        )

    t = temperature if temperature is not None else LLM_TEMPERATURE
    logger.debug("Creating LLM: model=%s temperature=%.1f", LLM_MODEL, t)

    return ChatGroq(
        model=LLM_MODEL,
        temperature=t,
        api_key=GROQ_API_KEY,
    )
