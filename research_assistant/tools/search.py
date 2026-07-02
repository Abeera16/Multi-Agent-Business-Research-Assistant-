"""
tools/search.py — Tavily web search tool wrapper.

Provides a single `run_search(query)` function that calls the Tavily API and
returns a list of normalised result dicts.  The Research Agent calls this
function directly; we deliberately keep tool code separate from agent logic
so it can be swapped (e.g. for SerpAPI) without touching agents.
"""

from __future__ import annotations

from typing import Any, Optional
from tavily import TavilyClient

from config.settings import TAVILY_API_KEY, TAVILY_MAX_RESULTS, TAVILY_SEARCH_DEPTH
from utils.logger import get_logger

logger = get_logger(__name__)


# Initialise client once at import time (reused across all searches)
_client: Optional[TavilyClient] = None


def _get_client() -> TavilyClient:
    """Lazily initialise and return the Tavily client."""
    global _client
    if _client is None:
        if not TAVILY_API_KEY:
            raise EnvironmentError(
                "TAVILY_API_KEY is not set. Add it to your .env file."
            )
        _client = TavilyClient(api_key=TAVILY_API_KEY)
    return _client


def run_search(query: str) -> list[dict[str, Any]]:
    """
    Execute a Tavily search and return normalised results.

    Each result dict contains:
        - title   (str)
        - url     (str)
        - content (str)  — snippet / extracted text
        - score   (float) — Tavily relevance score

    Args:
        query: The search string to send to Tavily.

    Returns:
        List of result dicts (may be empty if no results or on error).
    """
    logger.info("Tavily search → %s", query)
    try:
        client = _get_client()
        response = client.search(
            query=query,
            search_depth=TAVILY_SEARCH_DEPTH,
            max_results=TAVILY_MAX_RESULTS,
            include_answer=False,         # we synthesise ourselves
            include_raw_content=False,    # snippets are sufficient
        )
        results = response.get("results", [])
        logger.info("Tavily returned %d results", len(results))
        return [
            {
                "title": r.get("title", ""),
                "url": r.get("url", ""),
                "content": r.get("content", ""),
                "score": r.get("score", 0.0),
            }
            for r in results
        ]
    except Exception as exc:
        logger.error("Tavily search failed: %s", exc)
        return []


def format_results_for_llm(results: list[dict[str, Any]]) -> tuple[str, list[str]]:
    """
    Convert raw Tavily results into:
      1. A formatted string suitable for inclusion in an LLM prompt.
      2. A deduplicated list of source URLs.

    Args:
        results: Output from run_search().

    Returns:
        (formatted_text, source_urls)
    """
    if not results:
        return "No search results were found.", []

    lines: list[str] = []
    urls: list[str] = []

    for i, r in enumerate(results, start=1):
        lines.append(f"[Source {i}] {r['title']}")
        lines.append(f"URL: {r['url']}")
        lines.append(r["content"])
        lines.append("")  # blank line separator
        if r["url"]:
            urls.append(r["url"])

    return "\n".join(lines), urls
