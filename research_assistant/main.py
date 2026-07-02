"""
main.py — Primary entrypoint for the Multi-Agent Business Research Assistant.

Usage:
    python main.py

Before running, add your free API keys to the .env file:
    OPENAI_API_KEY  → https://platform.openai.com/api-keys  (free $5 credit on signup)
    TAVILY_API_KEY  → https://app.tavily.com                 (1000 free searches/month)

Default model: gpt-4o-mini (cheapest OpenAI model, ~$0.002 per query).
"""

import sys
import os

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# Validate API keys FIRST — prints a clear friendly error if .env isn't set up
from config.settings import validate_keys
validate_keys()

from cli import run_cli

if __name__ == "__main__":
    run_cli()
