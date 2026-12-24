# Architecture

The Council is one Python process: a FastAPI server that drives Google ADK agents and
streams each step to a static page over server-sent events (SSE). The Fact-Checker's
MCP server runs as a child process.

## Module map

| Module | Responsibility |
|---|---|
| `config.py` | Limits (2–4 panelists, 2 rounds, 8-second lookup timeout) and environment loading |
| `app.py` | ADK runner, in-memory sessions, retry with backoff for 429 and 503 responses |
| `providers.py` | Provider registry, precedence, in-memory credentials, model factory |
| `agents/` | Moderator, Panelist, Fact-Checker, and Synthesizer. Prompts are in `agents/instructions/` |
| `guardrails/input_guard.py` | Validates the question and refuses out-of-bounds requests |
| `guardrails/claim_guard.py` | Drops unsupported claims before synthesis |
| `orchestration/deliberation.py` | The bounded loop, from guard to verdict |
| `orchestration/fallback.py` | The fixed three-person panel used when recruiting fails |
| `orchestration/session_state.py` | Typed access to session state |
| `schemas/` | Pydantic models for the roster, turns, claims, verdict, and trace |
| `tools/factcheck_mcp/` | MCP server with two tools: `search_encyclopedia` and `get_article_summary` |
| `web/` | API, SSE stream, the home page (`/`) and the console (`/console`), with no build step or external assets |

## Design decisions

**A plain Python loop drives the agents.** Rounds and panel size are bounded by code, so
a run always ends. Reasoning stays inside the agents.

**Only the Fact-Checker has tools.** An ADK agent that uses tools cannot also declare an
output schema, so it returns free-form evidence and a second agent without tools turns
that into typed claims.

**Failures degrade visibly.** Recruiting, claim structuring, and synthesis each retry
once. After that:

| Step | Fallback |
|---|---|
| Recruiting | A fixed panel, with a notice on the page |
| Claim structuring | Every extracted claim is marked `uncertain` |
| Synthesis | A minimal brief that says synthesis was degraded, with low confidence |

**One provider per run.** The active provider is read once when a run starts. Changing
Settings mid-run affects only the next run.

**Sessions live in memory.** Follow-ups reuse the page's `session_id`. Restarting the
server clears everything.

## SSE events

Each configured stream starts with `run_config`. It ends with exactly one of `verdict`,
`refusal`, `clarify`, or `error`. In between come `recruit` or `fallback`, `turn`,
`tool_call`, `guardrail`, and `synthesize`.

## Run one agent

This uses Gemini and needs `GOOGLE_API_KEY`:

```bash
python scripts/run_one_agent.py moderator "Should a city ban gas leaf blowers by 2030?"
python scripts/run_one_agent.py factchecker "Claim: leaf blowers often use two-stroke engines."
```

The original research and contracts are in [`specs/`](../specs/).
