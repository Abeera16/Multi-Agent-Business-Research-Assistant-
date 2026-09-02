# 🔍 Dossier — Multi-Agent Business Research Assistant

A **LangGraph** multi-agent system that researches companies using live web
search (Tavily), supports **multi-turn conversations**, and includes
**human-in-the-loop clarification** when a query is ambiguous. Runs either
as an interactive **terminal CLI** or through a **web UI** — both drive the
exact same graph.

---

## Architecture

```
User Input
    │
    ▼
┌─────────────┐    needs_clarification    ┌──────────────────┐
│ Clarity     │ ─────────────────────────►│  Clarify         │
│ Agent       │                           │  (INTERRUPT ⏸️)  │
└──────┬──────┘◄──────────────────────────└──────────────────┘
       │ clear
       ▼
┌─────────────┐
│ Research    │  (Tavily web search)
│ Agent       │
└──────┬──────┘
       │
  ┌────┴────┐
  │         │
  │ score   │ score >= 6
  │ < 6     ├────────────────────────────────────────────┐
  ▼         │                                            │
┌─────────┐ │                                            │
│Validator│ │                                            │
│Agent    │ │                                            │
└────┬────┘ │                                            │
     │      │                                            │
insufficient│sufficient OR max attempts                  │
(< 3 tries) │                                            │
     │      │                                            ▼
     └──────┘                                  ┌─────────────────┐
          └──────────────────────────────────►│ Synthesis Agent  │
                                              └────────┬────────┘
                                                       │
                                                      END
```

## Agents

| Agent | Role | Key Output |
|-------|------|------------|
| **Clarity Agent** | Checks if the query names a specific company | `clarity_status`, `company_name` |
| **Research Agent** | Searches the web via Tavily (up to 5 targeted queries) | `research_findings`, `confidence_score` |
| **Validator Agent** | Quality-gates research completeness | `validation_result` |
| **Synthesis Agent** | Generates the structured final brief | `final_answer` |

---

## Project Structure

```
research_assistant/
├── cli.py                    # Interactive terminal entrypoint
├── main.py                   # Terminal launcher (validates keys, runs cli.py)
├── graph.py                  # LangGraph graph definition & routing
├── state.py                  # Shared TypedDict state schema
├── requirements.txt
├── .env                      # Your API keys & config (not committed)
│
├── agents/
│   ├── clarity_agent.py      # Determine query clarity
│   ├── research_agent.py     # Tavily search + confidence scoring
│   ├── validator_agent.py    # Validate research quality
│   └── synthesis_agent.py    # Generate structured answer
│
├── tools/
│   └── search.py             # Tavily API wrapper
│
├── config/
│   └── settings.py           # All configuration & env vars
│
├── utils/
│   ├── llm.py                # Shared LLM factory (ChatGroq)
│   └── logger.py             # Consistent logging setup
│
├── tests/
│   └── test_conversations.py # Reference test scenarios
│
├── api/
│   └── server.py             # FastAPI + WebSocket wrapper around the graph
│
└── static/                   # Web UI (served by api/server.py)
    ├── index.html
    ├── styles.css
    └── app.js
```

The web UI is purely an additional transport layer — `api/server.py` calls
the same `build_graph()` from `graph.py` that `cli.py` does. No agent logic
is duplicated between the two.

---

## Setup

### 1. Prerequisites

- Python 3.11+
- Groq API key → https://console.groq.com/keys (free tier, no card needed)
- Tavily API key → https://app.tavily.com (free tier, 1000 searches/month)

### 2. Install dependencies

```bash
cd research_assistant
pip install -r requirements.txt
```

This installs both the agent stack (LangGraph, LangChain, `langchain-groq`,
Tavily) and the web UI stack (FastAPI, Uvicorn, websockets).

### 3. Configure environment

Create `research_assistant/.env`:

```env
# ----------------------------------------------------------
# GROQ API KEY — https://console.groq.com/keys
# Free tier: 14,400 requests/day, no card needed
# ----------------------------------------------------------
GROQ_API_KEY=your-groq-api-key-here

# ----------------------------------------------------------
# TAVILY SEARCH API KEY (used by Research Agent)
# Free tier: 1000 searches/month — https://app.tavily.com
# ----------------------------------------------------------
TAVILY_API_KEY=your-tavily-api-key-here

# ----------------------------------------------------------
# MODEL SELECTION
# openai/gpt-oss-20b is Groq's current recommended model —
# fast and inexpensive. See "Model notes" below before
# changing this.
# ----------------------------------------------------------
LLM_MODEL=openai/gpt-oss-20b

# ----------------------------------------------------------
# Optional settings — defaults are fine, change if needed
# ----------------------------------------------------------
LLM_TEMPERATURE=0.2
TAVILY_MAX_RESULTS=6
TAVILY_SEARCH_DEPTH=advanced
CONFIDENCE_THRESHOLD=6.0
MAX_RESEARCH_ATTEMPTS=3
LOG_LEVEL=INFO
```

### 4. Run it — pick one

**Terminal CLI:**
```bash
python cli.py
```

**Web UI:**
```bash
uvicorn api.server:app --reload --port 8000
```
Then open **http://localhost:8000**. FastAPI serves the frontend and the
`/ws` WebSocket API from the same process — no separate frontend server or
build step needed.

---

## Web UI — how it works

- Each browser tab opens one WebSocket connection to `/ws`, getting its own
  `thread_id` — the same mechanism the CLI uses with LangGraph's
  `MemorySaver` checkpointer, so multiple people can use the UI at once
  without their conversations mixing.
- `graph.stream(...)` is blocking and network-bound (Groq + Tavily calls),
  so each turn runs on a background thread; progress events stream back to
  the browser as each agent node finishes, driving the live pipeline
  indicator in the sidebar (Clarity → Research → Validation → Synthesis).
- The human-in-the-loop clarification step (`interrupt()` in `graph.py`) is
  surfaced as a card in the chat. Whatever you type next is sent back as
  the resume value via LangGraph's `Command(resume=...)`, exactly like the
  CLI's `Prompt.ask` flow — just over the network instead of a terminal
  prompt.
- Retries (Validator sending Research back for another attempt) are
  reflected live: the Research step re-activates and the later steps reset
  to pending until the retry finishes.
- The sidebar's connection footer shows whichever model is actually
  configured in `.env`, sent by the server on connect — it won't go stale
  if you change `LLM_MODEL`.

---

## Usage Examples

### Basic company research
```
You: Tell me about Apple Inc
```

### Unclear query (triggers clarification interrupt)
```
You: Research that big social media company
🤔 Clarification needed: Could you specify which social media company?
You: I mean Meta / Facebook
```

### Follow-up questions (multi-turn memory)
```
You: Research Microsoft
[...full research brief...]

You: What about their competitors?
[...focuses on competitors, remembers it's Microsoft...]

You: Who is the CEO?
[...answers about Satya Nadella, still knows company is Microsoft...]
```

---

## Configuration Reference

| Variable | Default | Description |
|----------|---------|-------------|
| `GROQ_API_KEY` | required | Groq API key |
| `TAVILY_API_KEY` | required | Tavily search API key |
| `LLM_MODEL` | `openai/gpt-oss-20b` | Groq-hosted model to use |
| `LLM_TEMPERATURE` | `0.2` | LLM temperature (0 = deterministic) |
| `TAVILY_MAX_RESULTS` | `6` | Results per Tavily query |
| `TAVILY_SEARCH_DEPTH` | `advanced` | `basic` or `advanced` |
| `CONFIDENCE_THRESHOLD` | `6.0` | Min score to skip validation (0–10) |
| `MAX_RESEARCH_ATTEMPTS` | `3` | Max retries before forcing synthesis |
| `LOG_LEVEL` | `INFO` | `DEBUG`, `INFO`, `WARNING` |

### Model notes

Groq periodically retires older models. `llama-3.1-8b-instant` and
`llama-3.3-70b-versatile` have both been deprecated — if you see a
`model_not_found` / 404 error in the logs, that's why. Check
[Groq's deprecations page](https://console.groq.com/docs/deprecations) and
update `LLM_MODEL` in `.env` to a currently supported model (as of this
writing, `openai/gpt-oss-20b` and `openai/gpt-oss-120b` are Groq's
recommended replacements).

---

## Output Format

Every research brief follows this structure:

```markdown
## Overview
[Company description, industry, scale]

## Financials
[Revenue, profit, valuation, recent results]

## Recent News
[3-5 bullet points of latest developments]

## Leadership
[CEO, key executives, recent changes]

## Competitors
[Main rivals, market positioning]

## Risks & Challenges
[Key risk factors]

## Sources
[All source URLs from Tavily]
```

---

## Test Scenarios

See `tests/test_conversations.py` for four documented scenarios:

1. **Unclear query → clarification → research → synthesis**
2. **Clear query → high confidence → direct synthesis**
3. **Low confidence → validator loop → improved research**
4. **Multi-turn follow-ups using conversation memory**

Run the scenarios display:
```bash
python tests/test_conversations.py
```

---

## Extending the System

- **Add a new agent**: create `agents/my_agent.py`, register it in
  `graph.py`.
- **Change search provider**: replace `tools/search.py`'s implementation.
- **Persist conversations**: replace `MemorySaver` in `graph.py` with
  `SqliteSaver` (both the CLI and the web UI will pick this up
  automatically, since they both call `build_graph()`).
- **Restyle the web UI**: colors, type, and spacing are CSS custom
  properties at the top of `static/styles.css` (`--ink-950`, `--brass-400`,
  etc.).
- **Deploy the web UI**: put it behind your usual reverse proxy
  (nginx/Caddy) in front of Uvicorn, or run
  `uvicorn api.server:app --host 0.0.0.0 --port 8000` under a process
  manager.

---

## Troubleshooting

| Problem | Solution |
|---------|----------|
| `GROQ_API_KEY not set` | Add key to `.env` |
| `TAVILY_API_KEY not set` | Add key to `.env` |
| `model_not_found` / 404 from Groq | The configured `LLM_MODEL` has been deprecated — see **Model notes** above |
| `GraphInterrupt not caught` | Ensure LangGraph ≥ 0.2.0 |
| Every query needs clarification, even clear ones | Usually means the Clarity Agent's LLM call is failing silently (check logs for a stack trace) rather than the query itself being unclear |
| Low confidence on every query | Try a stronger model via `LLM_MODEL` |
| Agent loops (keeps retrying research) | Check `MAX_RESEARCH_ATTEMPTS` and `CONFIDENCE_THRESHOLD` in `.env` |
| Web UI sidebar doesn't animate / no response | Open the browser dev console — usually means the WebSocket to `/ws` failed to connect (firewall, wrong port, or server not running) |
| Web UI looks unstyled | Hard refresh (Ctrl/Cmd+Shift+R) — browsers aggressively cache `static/` assets |
