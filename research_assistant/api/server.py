"""
api/server.py — FastAPI web server for the Multi-Agent Business Research Assistant.

This wraps the existing LangGraph graph (graph.py) with a WebSocket API so a
web frontend can drive the same multi-agent pipeline that previously only
ran in the terminal (cli.py). The graph, agents, and state schema are
untouched — this is purely a new transport layer.

Run it with:
    cd research_assistant
    uvicorn api.server:app --reload --port 8000

Then open http://localhost:8000 in a browser. The static/ directory (the
frontend) is served from the same process, so there's nothing else to run.

Protocol (JSON over WebSocket at /ws)
--------------------------------------
Client → Server
    {"type": "message", "content": "<user text>"}
        Sent both for a brand-new research query AND for the answer to a
        clarification question — the server tracks which one it currently
        expects for this connection.

Server → Client
    {"type": "session_started", "thread_id": "..."}
    {"type": "progress_reset"}
        A new turn has begun; the frontend should reset its pipeline view.
    {"type": "progress", "node": "clarity"|"research"|"validator"|"synthesise",
     "attempt": <int|null>, "confidence": <float|null>, "sources_count": <int|null>}
        A node in the graph has finished running.
    {"type": "clarification", "question": "<text>"}
        The graph hit the human-in-the-loop interrupt; the next "message"
        from the client is treated as the answer to this question.
    {"type": "answer", "answer": "<markdown>", "company": "...",
     "confidence": <float|null>, "sources": [...]}
        The final research brief for this turn.
    {"type": "error", "message": "<text>"}
"""

from __future__ import annotations

import asyncio
import os
import queue
import sys
import threading
import uuid
from typing import Any, Optional

# ---------------------------------------------------------------------------
# Make sure the research_assistant package root is importable, regardless of
# the working directory this server is launched from (mirrors main.py).
# ---------------------------------------------------------------------------
_API_DIR = os.path.dirname(os.path.abspath(__file__))
_ROOT_DIR = os.path.dirname(_API_DIR)
if _ROOT_DIR not in sys.path:
    sys.path.insert(0, _ROOT_DIR)

from config.settings import validate_keys, LLM_MODEL  # noqa: E402

# Validate API keys up front, exactly like the CLI does, so a missing .env
# fails fast with a friendly message instead of a cryptic error mid-request.
validate_keys()

from fastapi import FastAPI, WebSocket, WebSocketDisconnect  # noqa: E402
from fastapi.middleware.cors import CORSMiddleware  # noqa: E402
from fastapi.staticfiles import StaticFiles  # noqa: E402
from langgraph.errors import GraphInterrupt  # noqa: E402
from langgraph.types import Command  # noqa: E402

from graph import build_graph  # noqa: E402
from state import default_state  # noqa: E402
from utils.logger import get_logger  # noqa: E402

logger = get_logger(__name__)

app = FastAPI(title="Dossier Research API", version="1.0.0")

# Permissive CORS so the frontend can also be served from a different origin
# during development (e.g. a Vite dev server). Harmless when same-origin.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ---------------------------------------------------------------------------
# Graph is expensive-ish to build (compiles the StateGraph) — build once and
# reuse across every WebSocket connection. Per-session isolation comes from
# each connection getting its own thread_id, which the MemorySaver
# checkpointer uses to keep conversations independent.
# ---------------------------------------------------------------------------
_graph = None


def get_graph():
    global _graph
    if _graph is None:
        _graph = build_graph()
    return _graph


# Order matches the graph topology in graph.py.
NODE_ORDER = ["clarity", "research", "validator", "synthesise"]


class TurnRunner:
    """
    Runs a single graph turn (from a fresh query, or a resume after a
    clarification interrupt) on a background thread and reports progress
    through a thread-safe queue, so the async WebSocket handler can forward
    events to the client as they happen without blocking the event loop on
    the graph's blocking (network-bound) calls.
    """

    def __init__(self, graph, config: dict):
        self.graph = graph
        self.config = config

    def run(self, input_value: Any, event_q: "queue.Queue[dict]") -> None:
        try:
            final_state: Optional[dict] = None
            for event in self.graph.stream(
                input_value, config=self.config, stream_mode="values"
            ):
                final_state = event
                self._emit_progress(event, event_q)
            event_q.put({"type": "final", "state": final_state or {}})
        except GraphInterrupt as exc:
            event_q.put({"type": "interrupt", "question": self._extract_question(exc)})
        except Exception as exc:  # noqa: BLE001 — surface any agent/tool error to the client
            logger.exception("Graph run failed")
            event_q.put({"type": "error", "message": str(exc)})
        finally:
            event_q.put({"type": "__done__"})

    @staticmethod
    def _emit_progress(event: dict, q: "queue.Queue[dict]") -> None:
        if event.get("clarity_status") is not None:
            q.put({"type": "node_done", "node": "clarity"})
        if event.get("research_findings") is not None:
            q.put(
                {
                    "type": "node_done",
                    "node": "research",
                    "attempt": event.get("attempts"),
                    "confidence": event.get("confidence_score"),
                    "sources_count": len(event.get("sources") or []),
                }
            )
        if event.get("validation_result") is not None:
            q.put(
                {
                    "type": "node_done",
                    "node": "validator",
                    "result": event.get("validation_result"),
                }
            )
        if event.get("final_answer") is not None:
            q.put({"type": "node_done", "node": "synthesise"})

    @staticmethod
    def _extract_question(exc: GraphInterrupt) -> str:
        """Pull the interrupt value (the clarification question) out of the exception."""
        try:
            interrupts = exc.args[0]
            if interrupts and hasattr(interrupts[0], "value"):
                return str(interrupts[0].value)
            return str(exc)
        except Exception:  # noqa: BLE001
            return "Could you please clarify your request?"


def _fresh_turn_state(current_state: dict, user_input: str) -> dict:
    """Same per-turn reset logic as cli.py: keep history/company_name, reset the rest."""
    return {
        **current_state,
        "user_query": user_input,
        "clarity_status": None,
        "clarification_msg": None,
        "research_findings": None,
        "confidence_score": None,
        "validation_result": None,
        "attempts": 0,
        "final_answer": None,
        "error": None,
    }


@app.websocket("/ws")
async def websocket_endpoint(ws: WebSocket) -> None:
    await ws.accept()

    graph = get_graph()
    thread_id = str(uuid.uuid4())
    config = {"configurable": {"thread_id": thread_id}}
    runner = TurnRunner(graph, config)

    current_state = default_state()
    awaiting_clarification = False

    await ws.send_json(
        {"type": "session_started", "thread_id": thread_id, "model": LLM_MODEL}
    )
    logger.info("WebSocket session started: %s", thread_id)

    loop = asyncio.get_event_loop()

    try:
        while True:
            msg = await ws.receive_json()
            if msg.get("type") != "message":
                continue

            user_input = str(msg.get("content") or "").strip()
            if not user_input:
                continue

            await ws.send_json({"type": "progress_reset"})

            if awaiting_clarification:
                input_value: Any = Command(resume=user_input)
                awaiting_clarification = False
            else:
                input_value = _fresh_turn_state(current_state, user_input)

            event_q: "queue.Queue[dict]" = queue.Queue()
            worker = threading.Thread(
                target=runner.run, args=(input_value, event_q), daemon=True
            )
            worker.start()

            while True:
                event = await loop.run_in_executor(None, event_q.get)
                etype = event["type"]

                if etype == "__done__":
                    break

                if etype == "node_done":
                    await ws.send_json(
                        {
                            "type": "progress",
                            "node": event["node"],
                            "attempt": event.get("attempt"),
                            "confidence": event.get("confidence"),
                            "sources_count": event.get("sources_count"),
                        }
                    )

                elif etype == "interrupt":
                    awaiting_clarification = True
                    await ws.send_json(
                        {"type": "clarification", "question": event["question"]}
                    )

                elif etype == "final":
                    final_state = event["state"]
                    current_state = final_state
                    if final_state.get("error"):
                        await ws.send_json(
                            {"type": "error", "message": final_state["error"]}
                        )
                    elif final_state.get("final_answer"):
                        await ws.send_json(
                            {
                                "type": "answer",
                                "answer": final_state["final_answer"],
                                "company": final_state.get("company_name"),
                                "confidence": final_state.get("confidence_score"),
                                "sources": final_state.get("sources", []),
                            }
                        )
                    else:
                        await ws.send_json(
                            {
                                "type": "error",
                                "message": "No answer was produced. Please try again.",
                            }
                        )

                elif etype == "error":
                    await ws.send_json({"type": "error", "message": event["message"]})

    except WebSocketDisconnect:
        logger.info("WebSocket session ended: %s", thread_id)
    except Exception:  # noqa: BLE001
        logger.exception("WebSocket handler crashed for session %s", thread_id)
        try:
            await ws.send_json(
                {"type": "error", "message": "The server hit an unexpected error."}
            )
        except Exception:  # noqa: BLE001
            pass


@app.get("/api/health")
async def health() -> dict:
    return {"status": "ok"}


# ---------------------------------------------------------------------------
# Serve the frontend (static/index.html, styles.css, app.js) from the same
# process, so `uvicorn api.server:app` is the only thing you need to run.
# Must be mounted last so it doesn't shadow the routes above.
# ---------------------------------------------------------------------------
_STATIC_DIR = os.path.join(_ROOT_DIR, "static")
app.mount("/", StaticFiles(directory=_STATIC_DIR, html=True), name="static")