"""
agents/validator_agent.py — Validator Agent

Responsibility:
  Assess whether the research findings are complete and relevant enough to
  produce a high-quality answer.  Acts as a quality gate between research
  and synthesis.

Routing:
  → "insufficient" AND attempts < MAX  → back to Research Agent (retry)
  → "sufficient"   OR  attempts >= MAX → Synthesis Agent
"""

import json
from langchain_core.messages import HumanMessage, SystemMessage

from state import ResearchState, ConversationTurn
from utils import get_llm, get_logger
from config.settings import MAX_RESEARCH_ATTEMPTS

logger = get_logger(__name__)

# ── Validation prompt ────────────────────────────────────────────────────────

SYSTEM_PROMPT = """You are a Research Validator for a business intelligence system.

Evaluate the research findings provided and decide whether they are SUFFICIENT
or INSUFFICIENT to answer the user's query.

Mark as SUFFICIENT when the findings:
  - Contain at least some factual information about the company
  - Address the main intent of the user query (even partially)
  - Include at least one credible source

Mark as INSUFFICIENT when:
  - The findings are empty or consist only of error messages
  - The content is clearly about a different company or entirely off-topic
  - There is zero usable information

Return ONLY a valid JSON object (no markdown):
{
  "validation_result": "sufficient" | "insufficient",
  "reason": "<one-sentence explanation>",
  "missing_areas": ["<topic1>", "<topic2>"]   // empty list if sufficient
}
"""


def validator_agent(state: ResearchState) -> dict:
    """
    LangGraph node: Validator Agent.

    Reads:  state.research_findings, state.user_query, state.company_name,
            state.attempts
    Writes: state.validation_result, state.history
    """
    logger.info(
        "=== Validator Agent (attempt %d / %d) ===",
        state.get("attempts", 0), MAX_RESEARCH_ATTEMPTS,
    )

    findings = state.get("research_findings", "") or ""
    query = state.get("user_query", "")
    company = state.get("company_name", "")
    history = state.get("history", [])

    # Truncate findings for token efficiency — the LLM only needs a sample
    findings_excerpt = findings[:3000] if findings else "(empty)"

    user_content = f"""Company: {company}
User query: {query}

Research findings (excerpt):
{findings_excerpt}

Evaluate and return JSON."""

    llm = get_llm(temperature=0.0)
    messages = [
        SystemMessage(content=SYSTEM_PROMPT),
        HumanMessage(content=user_content),
    ]

    try:
        response = llm.invoke(messages)
        raw = response.content.strip()
        logger.debug("Validator raw response: %s", raw)

        if raw.startswith("```"):
            raw = raw.split("```")[1]
            if raw.startswith("json"):
                raw = raw[4:]

        parsed = json.loads(raw)
        validation_result: str = parsed.get("validation_result", "sufficient")
        reason: str = parsed.get("reason", "")
        missing: list[str] = parsed.get("missing_areas", [])

    except Exception as exc:
        logger.error("Validator parse error: %s", exc)
        # On parse failure, pass through to synthesis to avoid infinite loops
        validation_result = "sufficient"
        reason = "Validation failed — defaulting to sufficient"
        missing = []

    logger.info("validation_result=%s reason=%s", validation_result, reason)

    updated_history = history + [
        ConversationTurn(
            role="system",
            content=(
                f"[Validator Agent] result={validation_result} "
                f"missing={missing} reason={reason}"
            ),
            agent="validator_agent",
        )
    ]

    return {
        "validation_result": validation_result,
        "history": updated_history,
    }


# ── Routing function ─────────────────────────────────────────────────────────

def route_after_validation(state: ResearchState) -> str:
    """
    Conditional edge: decide next node after Validator Agent.

    Logic:
      - If insufficient AND we haven't hit the retry cap → re-research
      - Otherwise → synthesise regardless (don't leave user waiting)

    Returns:
        "research"   → retry Research Agent
        "synthesise" → proceed to Synthesis Agent
    """
    result = state.get("validation_result", "sufficient")
    attempts = state.get("attempts", 0)

    if result == "insufficient" and attempts < MAX_RESEARCH_ATTEMPTS:
        logger.info(
            "Routing → research (insufficient, attempt %d/%d)",
            attempts, MAX_RESEARCH_ATTEMPTS,
        )
        return "research"

    logger.info(
        "Routing → synthesise (result=%s, attempts=%d/%d)",
        result, attempts, MAX_RESEARCH_ATTEMPTS,
    )
    return "synthesise"
