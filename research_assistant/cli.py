"""
cli.py — Interactive CLI for the multi-agent business research assistant.

Usage:
    python cli.py

The CLI maintains a persistent conversation session so follow-up questions
like "What about their competitors?" work correctly without re-specifying
the company name.

Key behaviours:
  - Each user message is fed into the LangGraph graph as a new invocation.
  - The same thread_id is reused across turns so the checkpointer preserves
    state (history, company_name, etc.) between turns.
  - When the graph hits the `clarify` interrupt node, the CLI catches the
    GraphInterrupt, displays the clarification question, and resumes the
    graph with the user's answer.
  - Type 'exit', 'quit', or press Ctrl+C to end the session.
"""

import sys
import uuid

from rich.console import Console
from rich.markdown import Markdown
from rich.panel import Panel
from rich.prompt import Prompt
from rich.rule import Rule
from rich.text import Text
from langgraph.errors import GraphInterrupt

from graph import build_graph
from state import default_state
from utils.logger import get_logger

logger = get_logger(__name__)
console = Console()


# ---------------------------------------------------------------------------
# Banner / helpers
# ---------------------------------------------------------------------------

BANNER = """
╔══════════════════════════════════════════════════════════╗
║      🔍  Multi-Agent Business Research Assistant         ║
║         Powered by LangGraph + Tavily + GPT-4o           ║
╚══════════════════════════════════════════════════════════╝
"""

HELP_TEXT = (
    "Ask me to research any company. Examples:\n"
    "  • 'Tell me about Apple'\n"
    "  • 'Research Tesla'\n"
    "  • 'What about their competitors?'  (follow-up)\n"
    "  • 'Who is the CEO?'                (follow-up)\n\n"
    "Type [bold]exit[/bold] or [bold]quit[/bold] to end the session."
)


def print_banner() -> None:
    console.print(BANNER, style="bold cyan")
    console.print(Panel(HELP_TEXT, title="How to use", border_style="dim"))
    console.print()


def print_answer(answer: str) -> None:
    """Render the final answer as rich Markdown."""
    console.print(Rule("Research Brief", style="bold blue"))
    console.print(Markdown(answer))
    console.print(Rule(style="dim"))
    console.print()


def print_status(msg: str, style: str = "yellow") -> None:
    console.print(f"  ⏳ {msg}", style=style)


def print_error(msg: str) -> None:
    console.print(f"  ❌ {msg}", style="bold red")


# ---------------------------------------------------------------------------
# Main conversation loop
# ---------------------------------------------------------------------------

def run_cli() -> None:
    """
    Entry point.  Builds the graph once and runs an infinite conversation
    loop until the user exits.
    """
    print_banner()

    # Build graph once; reuse across the session
    try:
        graph = build_graph()
    except Exception as exc:
        print_error(f"Failed to initialise graph: {exc}")
        sys.exit(1)

    # A single thread_id links all turns in this session.
    # The MemorySaver checkpointer uses it to restore state between invocations.
    thread_id = str(uuid.uuid4())
    config = {"configurable": {"thread_id": thread_id}}

    # Initialise state for the first turn
    current_state = default_state()

    console.print("  Session started. Thread ID:", thread_id, style="dim")
    console.print()

    while True:
        # ── Get user input ───────────────────────────────────────────────────
        try:
            user_input = Prompt.ask("[bold green]You[/bold green]").strip()
        except (KeyboardInterrupt, EOFError):
            console.print("\n  Goodbye! 👋", style="bold cyan")
            break

        if not user_input:
            continue

        if user_input.lower() in {"exit", "quit", "q"}:
            console.print("\n  Goodbye! 👋", style="bold cyan")
            break

        # ── Prepare state for this turn ──────────────────────────────────────
        # Merge in the new user query; carry over history and company_name
        turn_state = {
            **current_state,
            "user_query": user_input,
            # Reset per-turn fields (but keep history and company_name)
            "clarity_status": None,
            "clarification_msg": None,
            "research_findings": None,
            "confidence_score": None,
            "validation_result": None,
            "attempts": 0,
            "final_answer": None,
            "error": None,
        }

        print_status("Processing your query…")
        console.print()

        # ── Run graph with interrupt handling ────────────────────────────────
        try:
            result_state = _run_with_interrupt_handling(
                graph, turn_state, config, console
            )
        except Exception as exc:
            logger.exception("Unexpected graph error")
            print_error(f"An unexpected error occurred: {exc}")
            continue

        # ── Display result ───────────────────────────────────────────────────
        if result_state.get("error"):
            print_error(result_state["error"])
        elif result_state.get("final_answer"):
            print_answer(result_state["final_answer"])
        else:
            print_error("No answer was produced. Please try again.")

        # Persist state for next turn (carries history, company_name, etc.)
        current_state = result_state


# ---------------------------------------------------------------------------
# Graph execution with interrupt support
# ---------------------------------------------------------------------------

def _run_with_interrupt_handling(
    graph,
    initial_state: dict,
    config: dict,
    console: Console,
) -> dict:
    """
    Invoke the graph and handle human-in-the-loop interrupts gracefully.

    If the graph hits the `clarify` interrupt node, this function:
      1. Displays the clarification question to the user.
      2. Collects the user's answer.
      3. Resumes the graph with the answer injected into the state.

    Repeats until the graph reaches END or an error occurs.
    """
    state = initial_state

    while True:
        try:
            # Stream events so we can show progress to the user
            final_state = None

            for event in graph.stream(state, config=config, stream_mode="values"):
                final_state = event
                _print_progress(event, console)

            return final_state or state

        except GraphInterrupt as interrupt_exc:
            # ── Human-in-the-loop: clarification needed ──────────────────────
            # Extract the question surfaced by interrupt()
            question = _extract_interrupt_question(interrupt_exc)

            console.print()
            console.print(
                Panel(
                    f"[bold yellow]🤔 Clarification needed:[/bold yellow]\n\n{question}",
                    border_style="yellow",
                )
            )

            try:
                clarification = Prompt.ask(
                    "[bold green]You[/bold green]"
                ).strip()
            except (KeyboardInterrupt, EOFError):
                console.print("\n  Session interrupted.", style="bold red")
                return state

            if not clarification:
                clarification = "Please research any relevant company."

            console.print()

            # Resume: inject the clarification as the new user_query.
            # LangGraph resume works by passing the interrupt value via
            # Command(resume=...) — here we restart the graph node after
            # the interrupt by updating state and re-invoking.
            # We use graph.invoke with the Command pattern for clean resumption.
            from langgraph.types import Command

            try:
                resumed = graph.invoke(
                    Command(resume=clarification),
                    config=config,
                )
                return resumed
            except GraphInterrupt as inner_interrupt:
                # Handle nested interrupts (shouldn't happen but defensive)
                inner_question = _extract_interrupt_question(inner_interrupt)
                console.print(f"[yellow]Follow-up: {inner_question}[/yellow]")
                inner_answer = Prompt.ask("[bold green]You[/bold green]").strip()
                resumed = graph.invoke(
                    Command(resume=inner_answer),
                    config=config,
                )
                return resumed


def _extract_interrupt_question(exc: GraphInterrupt) -> str:
    """Pull the interrupt value (our clarification question) from the exception."""
    try:
        # GraphInterrupt stores interrupt data in args[0] as a tuple of Interrupt objects
        interrupts = exc.args[0]
        if interrupts and hasattr(interrupts[0], "value"):
            return str(interrupts[0].value)
        return str(exc)
    except Exception:
        return "Could you please clarify your request?"


def _print_progress(event: dict, console: Console) -> None:
    """Print lightweight progress hints as graph nodes complete."""
    # We detect which node just ran by checking which fields were updated
    hints = {
        "clarity_status": "✓ Clarity analysis complete",
        "research_findings": "✓ Research gathered",
        "validation_result": "✓ Research validated",
        "final_answer": "✓ Synthesis complete",
    }
    for field, msg in hints.items():
        if event.get(field) is not None:
            if field == "confidence_score":
                score = event.get("confidence_score", 0)
                console.print(f"  📊 Confidence score: {score:.1f}/10", style="dim")
            else:
                console.print(f"  {msg}", style="dim")


# ---------------------------------------------------------------------------
# Entrypoint
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    run_cli()
