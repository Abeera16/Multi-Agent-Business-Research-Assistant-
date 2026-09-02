"""
config/settings.py — Centralised configuration & environment loading.

All API keys, model names, and tuneable constants live here so they can be
changed in one place without touching agent logic.

MODEL COSTS (approximate per full research query):
    llama-3.1-8b-instant   very low cost  ← DEFAULT — fast and efficient
    llama-3.1-70b-versatile higher quality ← still inexpensive on Groq

Groq and Tavily offer FREE tiers:
    Groq   → https://console.groq.com/keys
    Tavily → https://app.tavily.com                 (1000 free searches/month)
"""

import os
import sys
from dotenv import load_dotenv

# Load .env from the project root
load_dotenv()


# ---------------------------------------------------------------------------
# LLM settings — Groq's hosted models are fast and free-tier friendly
# ---------------------------------------------------------------------------
GROQ_API_KEY: str = os.getenv("GROQ_API_KEY", "")
# llama-3.1-8b-instant was decommissioned by Groq — openai/gpt-oss-20b is
# Groq's recommended replacement, so it's now the default when LLM_MODEL
# isn't set in .env.
LLM_MODEL: str = os.getenv("LLM_MODEL", "openai/gpt-oss-20b")
LLM_TEMPERATURE: float = float(os.getenv("LLM_TEMPERATURE", "0.2"))

# ---------------------------------------------------------------------------
# Tavily search settings
# ---------------------------------------------------------------------------
TAVILY_API_KEY: str = os.getenv("TAVILY_API_KEY", "")
TAVILY_MAX_RESULTS: int = int(os.getenv("TAVILY_MAX_RESULTS", "6"))
TAVILY_SEARCH_DEPTH: str = os.getenv("TAVILY_SEARCH_DEPTH", "advanced")  # basic|advanced

# ---------------------------------------------------------------------------
# Research / validation thresholds
# ---------------------------------------------------------------------------
CONFIDENCE_THRESHOLD: float = float(os.getenv("CONFIDENCE_THRESHOLD", "6.0"))
MAX_RESEARCH_ATTEMPTS: int = int(os.getenv("MAX_RESEARCH_ATTEMPTS", "3"))

# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------
LOG_LEVEL: str = os.getenv("LOG_LEVEL", "INFO")


# ---------------------------------------------------------------------------
# Startup key validator — called by main.py before graph boots
# ---------------------------------------------------------------------------

def validate_keys() -> None:
    """
    Check that required API keys are set. Print a helpful message and exit
    gracefully if any are missing — better than a cryptic API error later.
    """
    missing = []

    if not GROQ_API_KEY or GROQ_API_KEY == "your-groq-api-key-here":
        missing.append(
            "  GROQ_API_KEY  → get free key at: https://console.groq.com/keys"
        )

    if not TAVILY_API_KEY or TAVILY_API_KEY == "your-tavily-api-key-here":
        missing.append(
            "  TAVILY_API_KEY  → get free key at: https://app.tavily.com"
        )

    if missing:
        print("\n" + "=" * 60)
        print("  ❌  Missing API keys in your .env file")
        print("=" * 60)
        print("\n  Open the .env file in the project folder and add:\n")
        for m in missing:
            print(m)
        print("\n  Both keys are FREE to get — see URLs above.")
        print("  After adding them, save .env and run python main.py again.\n")
        sys.exit(1)