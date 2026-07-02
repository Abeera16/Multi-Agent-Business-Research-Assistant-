# 🔍 Multi-Agent Business Research Assistant

A production-grade **LangGraph** multi-agent system that researches companies
using live web search (Tavily), supports **multi-turn conversations**, and includes
**human-in-the-loop clarification** when queries are ambiguous.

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
| **Clarity Agent** | Checks if query names a specific company | `clarity_status`, `company_name` |
| **Research Agent** | Searches web via Tavily (5 targeted queries) | `research_findings`, `confidence_score` |
| **Validator Agent** | Quality-gates research completeness | `validation_result` |
| **Synthesis Agent** | Generates structured final answer | `final_answer` |

---

## Project Structure

```
research_assistant/
├── cli.py                    # Interactive CLI entrypoint
├── graph.py                  # LangGraph graph definition & routing
├── state.py                  # Shared TypedDict state schema
├── requirements.txt
├── .env.example              # Environment variable template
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
│   ├── llm.py                # Shared LLM factory (ChatOpenAI)
│   └── logger.py             # Consistent logging setup
│
└── tests/
    └── test_conversations.py # Reference test scenarios
```

---

## Setup

### 1. Prerequisites

- Python 3.11+
- OpenAI API key → https://platform.openai.com/api-keys
- Tavily API key → https://app.tavily.com (free tier available)

### 2. Install dependencies

```bash
cd research_assistant
pip install -r requirements.txt
```

### 3. Configure environment

```bash
cp .env.example .env
# Edit .env and add your API keys:
#   OPENAI_API_KEY=sk-...
#   TAVILY_API_KEY=tvly-...
```

### 4. Run the CLI

```bash
python cli.py
```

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
| `OPENAI_API_KEY` | required | OpenAI API key |
| `TAVILY_API_KEY` | required | Tavily search API key |
| `LLM_MODEL` | `gpt-4o-mini` | OpenAI model to use |
| `LLM_TEMPERATURE` | `0.2` | LLM temperature (0=deterministic) |
| `TAVILY_MAX_RESULTS` | `6` | Results per Tavily query |
| `TAVILY_SEARCH_DEPTH` | `advanced` | `basic` or `advanced` |
| `CONFIDENCE_THRESHOLD` | `6.0` | Min score to skip validation (0-10) |
| `MAX_RESEARCH_ATTEMPTS` | `3` | Max retries before forcing synthesis |
| `LOG_LEVEL` | `INFO` | `DEBUG`, `INFO`, `WARNING` |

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

- **Add a new agent**: Create `agents/my_agent.py`, register it in `graph.py`
- **Change search provider**: Replace `tools/search.py` implementation
- **Persist conversations**: Replace `MemorySaver` in `graph.py` with `SqliteSaver`
- **Add streaming output**: Replace `graph.stream()` in `cli.py` with token callbacks

---

## Troubleshooting

| Problem | Solution |
|---------|----------|
| `OPENAI_API_KEY not set` | Add key to `.env` file |
| `TAVILY_API_KEY not set` | Add key to `.env` file |
| `GraphInterrupt not caught` | Ensure LangGraph ≥ 0.2.0 |
| Low confidence on every query | Try `LLM_MODEL=gpt-4o` for better scoring |
| Agent loops infinitely | Check `MAX_RESEARCH_ATTEMPTS=3` in `.env` |
