"""
agents/synthesis_agent.py — Synthesis Agent

Responsibility:
  Generate a final, structured, well-cited answer for the user by combining:
    - The raw research findings (from Tavily)
    - The full conversation history (for follow-up context)
    - The confidence score (to calibrate hedging language)

Output sections (always included, "N/A" if data missing):
  1. Overview
  2. Financials
  3. Recent News
  4. Leadership
  5. Competitors
  6. Risks & Challenges
  7. Sources

Routes to: END (terminal node)
"""

from langchain_core.messages import HumanMessage, SystemMessage

from state import ResearchState, ConversationTurn
from utils import get_llm, get_logger

logger = get_logger(__name__)

# ── Synthesis prompt ─────────────────────────────────────────────────────────

SYSTEM_PROMPT = """You are a Senior Business Intelligence Analyst producing a
structured research brief.

Your output MUST follow this exact structure (use markdown headers):

## Overview
<2-3 sentences about what the company does, industry, and scale>

## Financials
<Revenue, profit, valuation, recent financial results. If unknown, say "Financial data not available from current sources.">

## Recent News
<Bullet points of the 3-5 most recent notable developments>

## Leadership
<CEO name, key executives, any recent leadership changes>

## Competitors
<Main competitors and brief market positioning. If not asked, mention 2-3 key rivals briefly.>

## Risks & Challenges
<Key risks: regulatory, competitive, financial, operational. If unknown, say so.>

## Sources
<List all URLs from the research. One per line, as plain URLs.>

Additional rules:
- Be factual and cite specific numbers when available
- If you are uncertain about a fact, prefix it with "⚠️ Unverified:"
- For follow-up questions, focus the answer on what was asked while preserving context
- Never fabricate financial figures — use ⚠️ Unverified if unsure
- Keep the tone professional and concise
- Confidence score below 6 means data may be incomplete — acknowledge this
"""


def synthesis_agent(state: ResearchState) -> dict:
    """
    LangGraph node: Synthesis Agent.

    Reads:  state.research_findings, state.company_name, state.user_query,
            state.history, state.confidence_score, state.sources
    Writes: state.final_answer, state.history
    """
    logger.info("=== Synthesis Agent ===")

    company = state.get("company_name", "Unknown Company")
    query = state.get("user_query", "")
    findings = state.get("research_findings") or "No research data available."
    confidence = state.get("confidence_score") or 0.0
    sources = state.get("sources", [])
    history = state.get("history", [])

    # Build conversation context for multi-turn awareness
    conversation_context = _format_conversation_for_synthesis(history)

    # Append sources to findings so they appear in the Sources section
    sources_block = "\n".join(sources) if sources else "No sources collected."

    # Truncate findings for token safety (Groq free tier limit)
    truncated_findings = findings[:3000] if findings else "No research data available."

    user_content = f"""Company: {company}
User's current question: {query}
Research confidence score: {confidence:.1f}/10

Conversation context (for follow-up awareness):
{conversation_context}

--- RAW RESEARCH FINDINGS ---
{truncated_findings}

--- COLLECTED SOURCE URLS ---
{sources_block}

Now generate the structured research brief. Focus on what the user asked.
If this is a follow-up question, answer it directly while keeping the full structure."""

    llm = get_llm(temperature=0.3)  # slight creativity for readable prose
    messages = [
        SystemMessage(content=SYSTEM_PROMPT),
        HumanMessage(content=user_content),
    ]

    try:
        response = llm.invoke(messages)
        final_answer = response.content.strip()
        logger.info("Synthesis complete (%d chars)", len(final_answer))

    except Exception as exc:
        logger.error("Synthesis Agent error: %s", exc)
        final_answer = (
            f"**Research completed for {company}** but the synthesis step "
            f"encountered an error: {exc}\n\nRaw findings are available in logs."
        )

    # Append user query and assistant answer to public conversation history
    updated_history = history + [
        ConversationTurn(
            role="user",
            content=query,
            agent=None,
        ),
        ConversationTurn(
            role="assistant",
            content=final_answer,
            agent="synthesis_agent",
        ),
    ]

    return {
        "final_answer": final_answer,
        "history": updated_history,
    }


# ── Helpers ──────────────────────────────────────────────────────────────────

def _format_conversation_for_synthesis(history: list[ConversationTurn]) -> str:
    """
    Extract only user/assistant turns (skip internal agent notes) and format
    them as a readable conversation for the synthesis prompt.
    """
    lines: list[str] = []
    # Show last 8 public turns to keep context manageable
    public_turns = [t for t in history if not t.get("agent") or t["agent"] == "synthesis_agent"]
    for turn in public_turns[-8:]:
        role = turn["role"].upper()
        lines.append(f"{role}: {turn['content'][:500]}")  # truncate long answers
    return "\n".join(lines) if lines else "(this is the first query)"
