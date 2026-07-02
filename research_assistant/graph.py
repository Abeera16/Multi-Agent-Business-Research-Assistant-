"""
graph.py — LangGraph graph definition for the multi-agent research assistant.

Graph topology:
                        ┌─────────────┐
                        │  __start__  │
                        └──────┬──────┘
                               │
                        ┌──────▼──────┐
                        │   clarity   │   ← Clarity Agent
                        └──────┬──────┘
                               │
                    ┌──────────┴──────────┐
                    │ (conditional edge)  │
              needs_clarification       clear
                    │                    │
             ┌──────▼──────┐      ┌──────▼──────┐
             │   clarify   │      │  research   │   ← Research Agent
             │  (INTERRUPT)│      └──────┬──────┘
             └──────┬──────┘             │
                    │           ┌────────┴────────┐
                    │     low confidence       high confidence
                    │           │                 │
                    │    ┌──────▼──────┐          │
                    │    │  validator  │           │   ← Validator Agent
                    │    └──────┬──────┘           │
                    │           │                  │
                    │    ┌──────┴──────┐           │
                    │  insufficient  sufficient    │
                    │  (< max)        │            │
                    │    │     ┌──────▼──────┐     │
                    │    └────►│  research   │     │
                    │          └─────────────┘     │
                    │                              │
                    └──────────────┬───────────────┘
                                   │
                            ┌──────▼──────┐
                            │  synthesise │   ← Synthesis Agent
                            └──────┬──────┘
                                   │
                            ┌──────▼──────┐
                            │   __end__   │
                            └─────────────┘

Human-in-the-loop:
  The "clarify" node calls `interrupt()` which pauses graph execution.
  The CLI runner catches the interrupt, displays the clarification question,
  collects user input, updates the state, and calls `graph.invoke(...)` again
  to resume from the "clarity" node.
"""

from langgraph.graph import StateGraph, START, END
from langgraph.checkpoint.memory import MemorySaver
from langgraph.types import interrupt

from state import ResearchState, ConversationTurn
from agents import (
    clarity_agent,
    route_after_clarity,
    research_agent,
    route_after_research,
    validator_agent,
    route_after_validation,
    synthesis_agent,
)
from utils.logger import get_logger

logger = get_logger(__name__)


# ---------------------------------------------------------------------------
# Human-in-the-loop: clarification interrupt node
# ---------------------------------------------------------------------------

def clarify_node(state: ResearchState) -> dict:
    """
    LangGraph node: Human-in-the-loop clarification.

    This node calls `interrupt()` with the clarification question.
    LangGraph suspends execution here; the CLI runner catches the
    GraphInterrupt exception, shows the question to the user, collects
    the answer, and resumes the graph by updating the state with the
    clarified query.

    The updated user_query will then be routed back through the clarity
    agent on the next invocation.
    """
    question = state.get("clarification_msg") or (
        "Could you please specify the company name you'd like me to research?"
    )
    logger.info("Interrupting for clarification: %s", question)

    # interrupt() pauses the graph and surfaces the value to the caller.
    # The CLI captures this and returns user input as the resumed state update.
    clarified_answer = interrupt(question)

    history = state.get("history", [])
    updated_history = history + [
        ConversationTurn(
            role="user",
            content=clarified_answer,
            agent=None,
        )
    ]

    # Overwrite user_query with the clarified answer so Clarity Agent
    # re-evaluates with complete information on the next graph step.
    return {
        "user_query": clarified_answer,
        "history": updated_history,
        "clarity_status": None,   # reset so Clarity Agent re-evaluates
    }


# ---------------------------------------------------------------------------
# Graph builder
# ---------------------------------------------------------------------------

def build_graph() -> StateGraph:
    """
    Construct and compile the LangGraph StateGraph.

    Returns a compiled graph with:
      - MemorySaver checkpoint (enables multi-turn resumption)
      - Human-in-the-loop interrupt on the 'clarify' node
    """
    # ── Create graph with our state schema ──────────────────────────────────
    builder = StateGraph(ResearchState)

    # ── Register nodes ──────────────────────────────────────────────────────
    builder.add_node("clarity",    clarity_agent)
    builder.add_node("clarify",    clarify_node)    # interrupt node
    builder.add_node("research",   research_agent)
    builder.add_node("validator",  validator_agent)
    builder.add_node("synthesise", synthesis_agent)

    # ── Entry point ─────────────────────────────────────────────────────────
    builder.add_edge(START, "clarity")

    # ── Clarity → branch ────────────────────────────────────────────────────
    builder.add_conditional_edges(
        "clarity",
        route_after_clarity,
        {
            "clarify":   "clarify",    # needs more info → interrupt
            "research":  "research",   # clear query → start research
        },
    )

    # ── After clarification, loop back to clarity for re-evaluation ─────────
    builder.add_edge("clarify", "clarity")

    # ── Research → branch ───────────────────────────────────────────────────
    builder.add_conditional_edges(
        "research",
        route_after_research,
        {
            "validate":   "validator",   # low confidence → validate
            "synthesise": "synthesise",  # high confidence → synthesise
        },
    )

    # ── Validator → branch ──────────────────────────────────────────────────
    builder.add_conditional_edges(
        "validator",
        route_after_validation,
        {
            "research":   "research",    # insufficient → retry research
            "synthesise": "synthesise",  # sufficient or max attempts → finish
        },
    )

    # ── Synthesis → END ─────────────────────────────────────────────────────
    builder.add_edge("synthesise", END)

    # ── Compile with in-memory checkpointer (required for interrupt/resume) ──
    checkpointer = MemorySaver()
    graph = builder.compile(checkpointer=checkpointer)

    logger.info("Graph compiled successfully")
    return graph
