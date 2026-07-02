"""
state.py — Central state schema for the multi-agent research assistant.

All agents read from and write to this shared state. LangGraph passes the
state object between nodes; each agent returns a partial dict that is merged
into the running state via the reducer annotations defined below.
"""

from typing import Annotated, Any, Optional
from typing_extensions import TypedDict
from langgraph.graph.message import add_messages


# ---------------------------------------------------------------------------
# Conversation message type (lightweight, not LangChain BaseMessage)
# ---------------------------------------------------------------------------

class ConversationTurn(TypedDict):
    """A single turn in the multi-turn conversation history."""
    role: str          # "user" | "assistant" | "system"
    content: str
    agent: Optional[str]  # which agent produced this (for traceability)


# ---------------------------------------------------------------------------
# Main graph state
# ---------------------------------------------------------------------------

class ResearchState(TypedDict):
    """
    Shared state that flows through every node in the LangGraph graph.

    Field ownership:
      - user_query        → set by CLI input handler at each turn
      - company_name      → extracted by Clarity Agent, persisted across turns
      - history           → append-only conversation log (all agents append)
      - clarity_status    → set by Clarity Agent
      - clarification_msg → human-readable question set by Clarity Agent
      - research_findings → set by Research Agent
      - confidence_score  → set by Research Agent (0–10)
      - sources           → list of URLs from Tavily, set by Research Agent
      - validation_result → set by Validator Agent
      - attempts          → incremented by Research Agent, reset on new query
      - final_answer      → set by Synthesis Agent
      - error             → set by any agent on unexpected failure
    """

    # ── Conversation ────────────────────────────────────────────────────────
    history: list[ConversationTurn]   # full multi-turn conversation
    user_query: str                   # current user input

    # ── Clarity ─────────────────────────────────────────────────────────────
    company_name: Optional[str]       # extracted company, persisted across turns
    clarity_status: Optional[str]     # "clear" | "needs_clarification"
    clarification_msg: Optional[str]  # question to show user when unclear

    # ── Research ────────────────────────────────────────────────────────────
    research_findings: Optional[str]  # raw aggregated research text
    confidence_score: Optional[float] # 0–10 research confidence
    sources: list[str]                # source URLs from Tavily

    # ── Validation ──────────────────────────────────────────────────────────
    validation_result: Optional[str]  # "sufficient" | "insufficient"
    attempts: int                     # research retry counter (max 3)

    # ── Synthesis ───────────────────────────────────────────────────────────
    final_answer: Optional[str]       # structured final response for user

    # ── Meta ────────────────────────────────────────────────────────────────
    error: Optional[str]              # any unexpected error message


def default_state() -> ResearchState:
    """Return a fresh state with safe defaults for the very first turn."""
    return ResearchState(
        history=[],
        user_query="",
        company_name=None,
        clarity_status=None,
        clarification_msg=None,
        research_findings=None,
        confidence_score=None,
        sources=[],
        validation_result=None,
        attempts=0,
        final_answer=None,
        error=None,
    )
