"""
config/settings.py — Centralised configuration & environment loading.

All API keys, model names, and tuneable constants live here so they can be
changed in one place without touching agent logic.

MODEL COSTS (approximate per full research query):
  gpt-4o-mini   ~$0.002  ← DEFAULT — free-tier friendly, recommended
  gpt-3.5-turbo ~$0.003  ← also cheap, slightly older
  gpt-4o        ~$0.05   ← best quality, costs more

Both OpenAI and Tavily offer FREE tiers:
  OpenAI  → https://platform.openai.com/api-keys  (free $5 credit on signup)
  Tavily  → https://app.tavily.com                 (1000 free searches/month)
"""

import os
import sys
from dotenv import load_dotenv

# Load .env from the project root
load_dotenv()


# ---------------------------------------------------------------------------
# LLM settings — gpt-4o-mini is the cheapest OpenAI model, free-tier safe
# ---------------------------------------------------------------------------
OPENAI_API_KEY: str = os.getenv("OPENAI_API_KEY", "")
LLM_MODEL: str = os.getenv("LLM_MODEL", "gpt-4o-mini")   # cheapest, works great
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

    if not OPENAI_API_KEY or OPENAI_API_KEY == "your-openai-api-key-here":
        missing.append(
            "  OPENAI_API_KEY  → get free key at: https://platform.openai.com/api-keys"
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
