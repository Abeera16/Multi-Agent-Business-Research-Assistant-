"""
agents/clarity_agent.py — Clarity Agent

Responsibility:
  Determine whether the user's query is specific enough to research.
  A query is "clear" when it names a specific company/organisation.
  A query is "needs_clarification" when the company is ambiguous or missing.

Routing:
  → "clear"               : proceed to Research Agent
  → "needs_clarification" : interrupt the graph and prompt the user

Multi-turn awareness:
  The agent checks state.company_name (set on a prior turn) before asking
  for clarification — follow-up queries like "What about their CEO?" are
  automatically resolved using the already-known company.
"""

import json
from typing import Optional
from langchain_core.messages import HumanMessage, SystemMessage

from state import ResearchState, ConversationTurn
from utils import get_llm, get_logger

logger = get_logger(__name__)

# ── Prompt ──────────────────────────────────────────────────────────────────

SYSTEM_PROMPT = """You are a Clarity Agent for a business research assistant.

Your job is to analyse the user's query and decide whether it is specific enough
to research a company.

A query is CLEAR when:
- It names a specific, identifiable company (e.g. "Apple Inc", "Tesla", "HDFC Bank").
- It is a follow-up question and a company was already established in the conversation.

A query is NEEDS_CLARIFICATION when:
- No company name is present AND no company was established earlier.
- The company name is too ambiguous (e.g. "the big tech company").

Respond ONLY with a valid JSON object (no markdown, no extra text):
{
  "clarity_status": "clear" | "needs_clarification",
  "company_name": "<extracted company name or null>",
  "clarification_msg": "<friendly question to ask the user, or null if clear>"
}

Rules:
- If the conversation history already contains a company_name context,
  treat follow-up questions as CLEAR and echo back the same company_name.
- Extract the most specific company name mentioned.
- Never add commentary outside the JSON block.
"""


def clarity_agent(state: ResearchState) -> dict:
    """
    LangGraph node: Clarity Agent.

    Reads:  state.user_query, state.history, state.company_name
    Writes: state.clarity_status, state.company_name, state.clarification_msg
            state.history (appends the agent's internal note)
    """
    logger.info("=== Clarity Agent ===")
    llm = get_llm()

    user_query = state["user_query"]
    existing_company = state.get("company_name")
    history = state.get("history", [])

    # Build a compact history summary for context (last 6 turns)
    history_text = _format_history(history[-6:])

    user_content = f"""Conversation history:
{history_text}

Previously identified company: {existing_company or 'None'}

Current user query: {user_query}

Analyse and return JSON."""

    messages = [
        SystemMessage(content=SYSTEM_PROMPT),
        HumanMessage(content=user_content),
    ]

    try:
        response = llm.invoke(messages)
        raw = response.content.strip()
        logger.debug("Clarity Agent raw response: %s", raw)

        # Strip accidental markdown fences
        if raw.startswith("```"):
            raw = raw.split("```")[1]
            if raw.startswith("json"):
                raw = raw[4:]

        parsed = json.loads(raw)
        clarity_status: str = parsed.get("clarity_status", "needs_clarification")
        company_name: Optional[str] = parsed.get("company_name") or existing_company
        clarification_msg: Optional[str] = parsed.get("clarification_msg")

    except Exception as exc:
        logger.error("Clarity Agent JSON parse error: %s", exc)
        # Safe fallback — ask user to clarify rather than crash
        clarity_status = "needs_clarification"
        company_name = existing_company
        clarification_msg = (
            "Could you please specify the company name you'd like me to research?"
        )

    logger.info(
        "clarity_status=%s company=%s", clarity_status, company_name
    )

    # Append agent action to conversation history (for traceability)
    updated_history = history + [
        ConversationTurn(
            role="system",
            content=f"[Clarity Agent] status={clarity_status}, company={company_name}",
            agent="clarity_agent",
        )
    ]

    return {
        "clarity_status": clarity_status,
        "company_name": company_name,
        "clarification_msg": clarification_msg,
        "history": updated_history,
        # Reset research state for a new research cycle
        "research_findings": None,
        "confidence_score": None,
        "validation_result": None,
        "attempts": 0,
        "final_answer": None,
        "error": None,
    }


# ── Routing function (used in graph.py) ─────────────────────────────────────

def route_after_clarity(state: ResearchState) -> str:
    """
    Conditional edge: decide next node after Clarity Agent.

    Returns:
        "clarify"  → interrupt node (human-in-the-loop)
        "research" → Research Agent
    """
    if state.get("clarity_status") == "needs_clarification":
        logger.info("Routing → clarify (interrupt)")
        return "clarify"
    logger.info("Routing → research")
    return "research"


# ── Helpers ──────────────────────────────────────────────────────────────────

def _format_history(history: list[ConversationTurn]) -> str:
    """Convert the last N turns into a readable string for the prompt."""
    if not history:
        return "(no prior conversation)"
    lines = []
    for turn in history:
        role = turn["role"].upper()
        # Skip internal system notes to keep the prompt clean
        if turn.get("agent"):
            continue
        lines.append(f"{role}: {turn['content']}")
    return "\n".join(lines) if lines else "(no prior conversation)"
