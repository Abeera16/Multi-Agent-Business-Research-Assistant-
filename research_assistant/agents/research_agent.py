"""
agents/research_agent.py — Research Agent

Responsibility:
  Search the web for information about the target company using Tavily.
  Aggregate results and score confidence based on coverage.

Searches performed:
  1. <company> latest news
  2. <company> financials revenue earnings
  3. <company> CEO leadership team
  4. <company> competitors (if mentioned in query)
  5. <company> key developments products 2024 2025

Routing:
  → confidence_score < CONFIDENCE_THRESHOLD → Validator Agent
  → confidence_score >= CONFIDENCE_THRESHOLD → Synthesis Agent
"""

import json
from langchain_core.messages import HumanMessage, SystemMessage

from state import ResearchState, ConversationTurn
from tools.search import run_search, format_results_for_llm
from utils import get_llm, get_logger
from config.settings import CONFIDENCE_THRESHOLD

logger = get_logger(__name__)

# ── Confidence scoring prompt ────────────────────────────────────────────────

SCORING_PROMPT = """You are a research quality assessor.

Given the research findings below, score the confidence from 0 to 10 where:
  10 = Comprehensive: covers financials, news, leadership, products, competitors
   7 = Good: covers most areas with some gaps
   5 = Partial: only a few areas covered, significant gaps
   2 = Poor: very little useful information found
   0 = Nothing useful found

Return ONLY a JSON object:
{{
  "confidence_score": <float 0-10>,
  "assessment": "<one sentence explaining the score>"
}}

Research findings:
{findings}
"""


def research_agent(state: ResearchState) -> dict:
    """
    LangGraph node: Research Agent.

    Reads:  state.company_name, state.user_query, state.attempts
    Writes: state.research_findings, state.confidence_score, state.sources,
            state.attempts, state.history
    """
    logger.info("=== Research Agent (attempt %d) ===", state.get("attempts", 0) + 1)

    company = state.get("company_name", "")
    query = state.get("user_query", "")
    attempts = state.get("attempts", 0) + 1
    history = state.get("history", [])

    if not company:
        logger.error("Research Agent called without company_name")
        return {
            "error": "No company name available for research.",
            "attempts": attempts,
        }

    # ── Determine which searches to run ─────────────────────────────────────
    search_queries = _build_search_queries(company, query)
    logger.info("Running %d searches for: %s", len(search_queries), company)

    all_results = []
    all_urls: list[str] = []

    for sq in search_queries:
        results = run_search(sq)
        formatted, urls = format_results_for_llm(results)
        if formatted and formatted != "No search results were found.":
            all_results.append(f"### Search: {sq}\n{formatted}")
            all_urls.extend(urls)

    # Deduplicate URLs while preserving order
    seen: set[str] = set()
    unique_urls: list[str] = []
    for url in all_urls:
        if url not in seen:
            seen.add(url)
            unique_urls.append(url)

    # ── Aggregate findings ───────────────────────────────────────────────────
    if all_results:
        aggregated = "\n\n".join(all_results)
    else:
        aggregated = f"No substantial information found for {company}."

    # ── Score confidence via LLM ─────────────────────────────────────────────
    confidence_score, assessment = _score_confidence(aggregated)

    logger.info(
        "confidence_score=%.1f threshold=%.1f assessment=%s",
        confidence_score, CONFIDENCE_THRESHOLD, assessment,
    )

    updated_history = history + [
        ConversationTurn(
            role="system",
            content=(
                f"[Research Agent] attempt={attempts} "
                f"confidence={confidence_score:.1f} sources={len(unique_urls)}"
            ),
            agent="research_agent",
        )
    ]

    return {
        "research_findings": aggregated,
        "confidence_score": confidence_score,
        "sources": unique_urls,
        "attempts": attempts,
        "history": updated_history,
        "error": None,
    }


# ── Routing function ─────────────────────────────────────────────────────────

def route_after_research(state: ResearchState) -> str:
    """
    Conditional edge: decide next node after Research Agent.

    Returns:
        "validate" → Validator Agent (low confidence)
        "synthesise" → Synthesis Agent (sufficient confidence)
    """
    score = state.get("confidence_score", 0.0) or 0.0
    if score < CONFIDENCE_THRESHOLD:
        logger.info("Routing → validate (score=%.1f < %.1f)", score, CONFIDENCE_THRESHOLD)
        return "validate"
    logger.info("Routing → synthesise (score=%.1f >= %.1f)", score, CONFIDENCE_THRESHOLD)
    return "synthesise"


# ── Helpers ──────────────────────────────────────────────────────────────────

def _build_search_queries(company: str, user_query: str) -> list[str]:
    """
    Build a targeted list of search queries based on the company and what
    the user asked about.  Always includes core queries; adds optional ones
    when the user query mentions specific topics.
    """
    q = user_query.lower()

    queries = [
        f"{company} latest news 2025",
        f"{company} financial results revenue earnings",
        f"{company} CEO leadership management team",
        f"{company} products services key developments",
    ]

    # Conditionally add competitor search
    if any(kw in q for kw in ["competitor", "competition", "rival", "vs", "versus", "market"]):
        queries.append(f"{company} competitors market share analysis")

    # Conditionally add risk/challenge search
    if any(kw in q for kw in ["risk", "challenge", "problem", "issue", "lawsuit", "regulation"]):
        queries.append(f"{company} risks challenges regulatory issues")

    return queries


def _score_confidence(findings: str) -> tuple[float, str]:
    """
    Ask the LLM to score the quality of the aggregated research findings.
    Returns (score, assessment_text).
    """
    llm = get_llm(temperature=0.0)
    prompt = SCORING_PROMPT.format(findings=findings[:4000])  # truncate for token safety

    try:
        response = llm.invoke([HumanMessage(content=prompt)])
        raw = response.content.strip()

        if raw.startswith("```"):
            raw = raw.split("```")[1]
            if raw.startswith("json"):
                raw = raw[4:]

        parsed = json.loads(raw)
        score = float(parsed.get("confidence_score", 5.0))
        assessment = parsed.get("assessment", "")
        return max(0.0, min(10.0, score)), assessment  # clamp to [0, 10]

    except Exception as exc:
        logger.error("Confidence scoring failed: %s", exc)
        # Default to medium confidence so the graph doesn't loop forever
        return 5.0, "Scoring unavailable — defaulting to 5.0"
