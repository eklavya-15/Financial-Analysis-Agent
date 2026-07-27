# Financial Analysis Agent — Comprehensive Interview Preparation


## 1. Project Overview

### 1.1 What problem does this project solve?
The project is a single-user financial analysis copilot. Given a free-text query such as *“Evaluate Walmart financial performance and outlook”*, the system automatically:

1. Resolves which companies are being discussed.
2. Maps company names to stock tickers using Yahoo Finance search.
3. Pulls quantitative financial data (income, cash flow, profitability ratios) from `yfinance`.
4. Pulls recent structured business news from Finnhub and filters it for relevance.
5. Runs a set of deterministic metrics (gross margin, revenue growth, operating margin, ROE/ROA, FCF margin) in code.
6. Synthesizes the quantitative + qualitative information into a structured JSON report with per-company scores, rationales, outlooks, and confidence.
7. Streams progress back to the client over SSE or WebSocket.
8. Allows follow-up Q&A against the persisted analysis via a lightweight conversational agent.

### 1.2 High-level architecture

```
┌─────────────────┐
│  Client (HTML)  │
└────────┬────────┘
         │ POST /run?query=... (returns job_id)
         │ GET  /stream/{job_id} (Server-Sent Events)
         │ or   /ws/{job_id} (WebSocket)
         ▼
┌─────────────────────────────────────────────────────────┐
│                   FastAPI (app/api/api.py)              │
│  - CORS enabled for all origins                         │
│  - In-memory stream queues (app/stream.py)              │
└─────────────────────────────────────────────────────────┘
         │
         ▼ 
┌─────────────────────────────────────────────────────────┐
│                   Runner (app/api/routes/runner.py)       │
│  1. Initialize AgentState                                 │
│  2. Route to agents via intent_router                     │
│  3. Launch QuantAgent + NewsAgent concurrently            │
│  4. Synthesize with Synthesizer                           │
│  5. Persist temp state + report to JSON                   │
└─────────────────────────────────────────────────────────┘
         │
    ┌────┴────┬───────────┐
    ▼         ▼           ▼
Intent   QuantAgent  NewsAgent
Router   yfinance    Finnhub+aiohttp
         │           │
         └────┬──────┘
              ▼
       SynthesizerAgent (LLM structured output)
              │
              ▼
    ConversationAgent (follow-up Q&A)
```

### 1.3 Main features

| Feature | Code location | Implemented? |
|---|---|---|
| Streaming job orchestration | `app/api/api.py`, `app/api/routes/runner.py`, `app/stream.py` | Yes |
| Query routing & ticker resolution | `app/agent_router/intent_router.py` | Yes |
| Quantitative financial analysis | `app/agents/quant_agent.py`, `app/utils/quant_data/quant_function.py` | Yes |
| News ingestion & filtering | `app/agents/news_agent.py`, `app/utils/news_filter/finnub_news_filter.py` | Yes |
| Structured report synthesis | `app/agents/synthesizer_agent.py`, `app/utils/report_structured_ouptut.py` | Yes |
| Persisted state + reports | `app/state/store.py`, `app/state/persist_state.py`, `app/state/persist_report.py` | Partial (memory + JSON files) |
| Follow-up chat | `app/agents/conversation_agent.py` | Yes |
| Static demo UI | `frontend.html` | Yes (basic) |
| Authentication / authorization | — | **No** |
| Relational database (SQLite/Redis) | — | **No** (env vars exist but unused) |
| MCP server / indicators server / CLI / Streamlit UI / Critic / Logger / config.py | — | **Not implemented** (mentioned in README) |
| Tests / CI-CD / Docker / Nginx | — | **Not implemented** |

### 1.4 End-to-end request flow

1. Client calls `POST /run?query=Evaluate Apple`.
2. API creates a `uuid4` job id, creates an `asyncio.Queue`, and launches `run_agent_job(job_id, query)` as a background `asyncio.create_task`.
3. API immediately returns `{ "job_id": <uuid> }`.
4. Client opens `GET /stream/{job_id}` (SSE) or `WebSocket /ws/{job_id}`.
5. Runner initializes `AgentState` in application memory (`STATE` dict) and in `temp_states/{job_id}.json`.
6. Runner calls the `intent_router`, which uses the OpenAI Agents SDK (`Runner.run`) with `gpt-4o-mini` to extract companies and decide which sub-agents to run.
7. Router resolves each company to a ticker via Yahoo Finance search.
8. If `quant` is selected, `QuantAgent` fetches `yfinance` quarterly data and computes metrics.
9. If `news` is selected, `NewsAgent` concurrently fetches Finnhub news for every ticker and applies layer filters.
10. `SynthesizerAgent` invokes the configured LLM with the aggregated financials + events as JSON, asking for a strict `ReportSchema` structured output.
11. Runner finalizes status, writes the report to `reports/{job_id}.json`, writes the full state to `temp_states/{job_id}.json`, and sends `type: done` over the stream.
12. Client can later `GET /report/{job_id}`, `GET /state/{job_id}`, or `GET /chat/{job_id}?query=...`.

---

## 2. Tech Stack

### 2.1 Direct dependencies (`pyproject.toml`)

| Dependency | Version (locked) | Why it is used / chosen | Trade-off |
|---|---|---|---|
| **FastAPI** | 0.128.0 | Web framework for async HTTP + SSE/WebSocket endpoints. Chosen over Flask/Django because the whole pipeline is `async` and FastAPI has native support for `asyncio`, auto-validation, and `StreamingResponse`. | Heavier learning curve than Flask; async ecosystem requires care with blocking I/O. |
| **uvicorn** | 0.40.0 | ASGI server to run FastAPI. Standard pairing. | Requires reverse proxy for production. |
| **aiohttp** | 3.13.3 | Async HTTP client used inside the Finnhub news module. Chosen to keep news fetching non-blocking. | Could be replaced by `httpx`, which is already a transitive dependency of FastAPI/OpenAI/Together. |
| **openai** | 2.20.0 | Official SDK for OpenAI chat completions; used via `client.chat.completions.create/parse`. | Tied to OpenAI API format. |
| **openai-agents** | 0.9.0 | Provides the `agents.Agent` and `agents.Runner` API for the intent router. Used to get structured `RouteAgentResponse` with built-in execution loop. | Adds a layer of abstraction; tight coupling to OpenAI Agents SDK. |
| **together** | 2.1.1 | Together AI SDK for an alternative LLM provider. | Only instantiated when provider is `together`; otherwise unused. |
| **finnhub-python** | 2.4.27 | Official Finnhub client. Present as dependency, but actual news code uses direct `aiohttp` calls. | Dead dependency for runtime path; used only in `test/`. |
| **yfinance** | 1.1.0 | Free Yahoo Finance data scraping library. Chosen because it gives income statements, cash flows, and `ticker.info` without paid API credentials. | Yahoo can rate-limit or block; data quality/availability is not guaranteed for all tickers. |
| **pydantic** | 2.12.5 | Validation. Used for `RouteAgentResponse` and as a transitive dep of FastAPI/openai. | None significant. |
| **python-dotenv** | 1.2.1 | Loads `.env` in `app/utils/llm.py` and news module. | Ok for local dev, but `.env` is currently committed with secrets. |
| **openpyxl** | 3.1.5 | Excel export. Used only in `test/excel_export.py`. | Not part of production runtime. |

### 2.2 Transitive / key runtime libraries

| Library | Role |
|---|---|
| **pandas 3.0.0** | Financial metric transformations in `quant_function.py`. |
| **numpy 2.4.2** | Numeric backends for pandas/yfinance. |
| **httpx 0.28.1** | Used by the intent router for Yahoo ticker resolution; used by OpenAI/Together SDK internally. |
| **mcp 1.26.0** | Pulled in by `openai-agents`; no custom MCP server present in code. |
| **sse-starlette 3.2.0** | Pulled in by `mcp`; SSE endpoint is hand-written, so this dep is unused. |

### 2.3 Python environment

- **Python constraint**: `>=3.10,<3.13`.
- **Package manager**: `uv` (evidenced by `uv.lock` and `requirements.txt` autogenerated via `uv pip compile`).
- **Virtual environment**: `.venv/` is committed inside the repo on disk (large). `.gitignore` ignores `.venv/`, but the user’s working copy already contains it.

---

## 3. Folder Structure

```
Financial Analysis Agent - Backend/
├── app/
│   ├── __init__.py                  # Empty
│   ├── main.py                      # CLI entry; hard-coded query, runs non-streaming job
│   ├── api/
│   │   ├── api.py                   # FastAPI app + routes + CORS + SSE/WebSocket
│   │   └── routes/
│   │       └── runner.py            # Orchestrates agent jobs (streaming & non-streaming)
│   ├── agent_router/
│   │   └── intent_router.py         # Query → sub-agents + company ticker resolution
│   ├── agents/
│   │   ├── quant_agent.py           # Pulls yfinance data and caches metrics into state
│   │   ├── news_agent.py            # Concurrent Finnhub news fetcher
│   │   ├── synthesizer_agent.py     # LLM-based structured report generation
│   │   └── conversation_agent.py    # Follow-up Q&A over persisted state
│   ├── state/
│   │   ├── memory.py                # Global in-memory STATE dict
│   │   ├── schema_state.py          # AgentState dataclass
│   │   ├── schema_report.py         # ReportSchema dataclasses
│   │   ├── store.py                 # In-memory load/save/delete
│   │   ├── persist_state.py         # JSON disk persistence for full state
│   │   └── persist_report.py        # JSON disk persistence for clean report
│   ├── stream.py                    # Global `streams = {}` dict of queues
│   └── utils/
│       ├── llm.py                   # Multi-provider OpenAI-compatible LLM client
│       ├── report_structured_ouptut.py  # Structured LLM report wrapper + retry
│       ├── news_filter/
│       │   └── finnub_news_filter.py    # Finnhub async fetch + multi-layer filter
│       └── quant_data/
│           └── quant_function.py    # Deterministic financial metric calculations
├── test/                            # Experimental / scratch files, not test suite
├── temp_states/                     # Runtime persisted full-state JSON files
├── reports/                         # Runtime clean report JSON files
├── frontend.html                    # Static demo UI (SSE client)
├── notes.md                         # Hand-written sequence diagram
├── README.md                        # Out-of-sync aspirational README
├── pyproject.toml                   # Project metadata + deps
├── requirements.txt                 # uv-generated lockfile-style requirements
├── uv.lock                          # uv lockfile
├── .env                             # Secrets (currently present and unignored in working tree)
└── .gitignore                       # Standard Python ignores
```

---

## 4. Architecture & Request Lifecycle

### 4.1 Component communication

```
Client
  │ POST /run?query=...
  ▼
FastAPI
  │ create_task(run_agent_job)
  ▼
Runner ──► AgentRouter (OpenAI Agents SDK + httpx to Yahoo)
  │
  ├─► QuantAgent ──► yfinance (sync wrapper via asyncio.to_thread)
  ├─► NewsAgent ──► aiohttp ──► Finnhub API
  │
  ▼
SynthesizerAgent ──► OpenAI/Together/Gemini via custom `llm.py`
  │
  ▼
JSON state files (temp_states/{id}.json) + reports/{id}.json
  │
  ▼
SSE/WebSocket stream back to client
```

**Important**: There is no persistent database, no Redis usage despite `REDIS_URL` in `.env`, no authentication service, and no separate worker/queue system (e.g., Celery/ARQ/RQ). Everything lives in the FastAPI process memory and local disk.

### 4.2 Step-by-step request lifecycle (streaming path)

1. `POST /run` receives `query` as query parameter (not JSON body).
2. `uuid.uuid4()` generates `state_id`.
3. `streams[state_id] = asyncio.Queue()` creates a queue for progress events.
4. `asyncio.create_task(run_agent_job(state_id, query))` starts the pipeline without blocking the response.
5. Client receives `{ "job_id": state_id }`.
6. Client connects to `GET /stream/{state_id}`.
7. `event_generator` awaits the queue and yields Server-Sent Events of JSON payloads.
8. Inside `run_agent_job`:
   - Creates `AgentState`.
   - `save_state` writes to in-memory global `STATE`.
   - Puts `status: init` into the queue.
   - `route(query, state_id)` calls OpenAI Agents `Runner.run` (max 3 turns) to get `RouteAgentResponse`.
   - For each company in `resp.companies`, resolves ticker via `resolve_ticker` (httpx → Yahoo Finance).
   - Updates `state.companies`, `state.ticker`, and `state.conversation_context.companies`.
   - Spawns `QuantAgent` and `NewsAgent` concurrently with `asyncio.gather(..., return_exceptions=True)`.
   - `QuantAgent.run(state_id)` loops over `state.ticker`, calls `analyze_company` (wrapped sync `yfinance` logic).
   - `NewsAgent.run(state_id)` concurrently fetches filtered events for every ticker.
   - `Synthesizer.run(state_id)` builds a system prompt with the aggregated JSON, calls `generate_structured_report`.
   - `generate_structured_report` calls `chat(...)` with `response_format=ReportSchema` (structured output). It retries up to 2 times on JSON/decode failure.
   - `ReportSchema` is hydrated from the returned JSON and stored as `state.draft_report`.
   - Runner puts `result` and `done` events; persists JSON files; removes in-memory state; removes stream queue.
9. SSE generator sees `type: done`, breaks, and closes the stream.

### 4.3 Non-streaming lifecycle

`app/main.py` uses `run_agent_job_nostream(state_id, query)`:
- Same pipeline, but no queue, no progress messages, no cleanup.
- Prints `state.draft_report` after completion.
- Used as a pure CLI/batch entry point.

---

## 5. Authentication & Authorization

### 5.1 Actual implementation
**There is no authentication or authorization in this codebase.**

- No login/logout endpoints.
- No JWT, session cookies, API keys, or OAuth flow.
- No permission decorators on routes.
- CORS is configured as `allow_origins=["*"]`.
- All endpoints are fully public.

### 5.2 Token/cookie handling
- Not applicable.

### 5.3 Security measures currently present
- **None related to identity/access control**.
- The only security-adjacent choice is that job ids are UUIDs, which are unguessable.

### 5.4 Common interview questions & how to answer
- *“How do you authenticate users?”* → Currently the system is single-user / demo; there is no auth. Production should add OAuth2/JWT or API-key auth and remove `allow_origins=["*"]`.
- *“How do you prevent one user from reading another user’s report?”* → At present, anyone with the UUID can `GET /report/{id}` or `/state/{id}`. A real system needs user-scoped authorization and signed/encrypted URLs.
- *“Where are secrets stored?”* → In a committed `.env` file visible in the repo. This is a serious security flaw and must be rotated/ignored immediately.

---

## 6. Database

### 6.1 Persistent storage used in practice
There is **no database** in the conventional sense.

- Runtime state lives in a global Python dict: `app/state/memory.py` → `STATE: Dict[str, AgentState] = {}`.
- Full state is serialized to `temp_states/{state_id}.json`.
- Clean report product is serialized to `reports/{state_id}.json`.

`.env` declares `DB_TYPE=sqlite`, `DB_PATH=./data/agent_state.db`, and `REDIS_URL=redis://localhost:6379/0`, but these variables are never read by the application code.

### 6.2 Schema / models

**`AgentState`** (`app/state/schema_state.py`) — dataclass:
```python
@dataclass
class AgentState:
    state: str
    task: str
    companies: List[str]
    ticker: List[str]
    financial_metrics: Dict[str, Any]
    news_events: List[Dict[str, Any]]
    draft_report: ReportSchema | None
    conversation_context: Dict[str, Any]
    conversation_memory: str
```

**`ReportSchema`** (`app/state/schema_report.py`) — nested dataclasses:
- `summary: str`
- `financial_comparison: List[FinancialComparison]`
- `news_impact: List[NewsImpact]`
- `scores: List[CompanyScore]`
- `outlooks: List[CompanyOutlook]`
- `confidence: Literal["High", "Medium", "Low"]`

### 6.3 Relationships
- One `state_id` maps to one `AgentState`, one `temp_states/{id}.json`, and one `reports/{id}.json`.
- `companies` and `ticker` are parallel lists (index-aligned). This is fragile and can break if ordering or deduplication is introduced.

### 6.4 Indexes
- None. Disk files are named by UUID; lookup is O(1) filesystem access.
- In-memory dict lookup is O(1) average case.

### 6.5 Query optimization
- `QuantAgent` runs `yfinance` work in `asyncio.to_thread` so the event loop is not blocked.
- `NewsAgent` fetches each ticker concurrently with `asyncio.gather`.
- Disk writes are done on separate threads via `asyncio.to_thread(_write_to_disk, ...)`.

### 6.6 Potential improvements
- Replace JSON files with SQLite or PostgreSQL for transactional persistence, querying, and multi-user support.
- Add `created_at`, `updated_at`, and `user_id` columns.
- Normalize company↔ticker mapping from parallel lists to a `Dict[str, str]`.
- Add indexing on `(user_id, created_at)` and `(state_id)`.
- Add Redis/SQLite as a real job queue instead of in-memory `asyncio.Queue` so jobs survive server restarts and scale horizontally.

---

## 7. API Design

### 7.1 Endpoint inventory

| Method | Path | Purpose | Notes |
|---|---|---|---|
| `POST` | `/run?query=...` | Start a new analysis job | Returns `{job_id}`; launches background task |
| `GET` | `/report/{state_id}` | Retrieve final clean report | Synchronous, reads `reports/{state_id}.json` |
| `GET` | `/state/{job_id}` | Retrieve persisted full state | Uses async `get_persist_state_disk` |
| `GET` | `/chat/{job_id}?query=...` | Follow-up Q&A | Runs `ConversationAgent` over persisted state |
| `GET` | `/stream/{job_id}` | SSE progress stream | Returns `text/event-stream` with `X-Accel-Buffering: no` |
| `WebSocket` | `/ws/{job_id}` | Bidirectional progress stream | Accepts connection, streams same events |

### 7.2 Request/response flow per endpoint

**`POST /run`**
- Input: query string via query parameter.
- Validation: None (empty string accepted).
- Side effects: creates UUID, creates queue, starts background task.
- Response: `{"job_id": "<uuid>"}`.

**`GET /report/{state_id}`**
- Input: path parameter.
- Reads local JSON file. Returns 200 with file content or 200 with `{"error": "Report not exists"}`.
- No content-type enforcement or standardized error schema.

**`GET /state/{job_id}`**
- Returns the full serialized `AgentState` from `temp_states/{job_id}.json`.
- Returns `{"error": "State not exists"}` if missing.

**`GET /chat/{job_id}?query=...`**
- Loads persisted state, constructs a JSON payload with `context`, `memory`, `question`, and queries the configured LLM.
- Updates rolling memory and persists asynchronously.
- Returns the LLM answer string directly.

**`GET /stream/{job_id}`**
- Returns an SSE stream. Each event is `data: <json>\n\n`.
- Message types: `status`, `agent_start`, `processing`, `result`, `error`, `done`.
- If `job_id` not found, still creates a queue because of `if job_id not in streams: streams[job_id] = asyncio.Queue()` before reading. This means a request for a non-existent job will hang until timeout.

**`WebSocket /ws/{job_id}`**
- Waits up to 5 seconds for the queue to exist.
- Streams JSON events and closes after `done`.
- Cleans up `streams` and closes on disconnect.

### 7.3 Validation
- FastAPI validates path parameters as strings.
- No custom Pydantic request models for `/run` or `/chat`.
- The query is passed directly into the LLM router system prompt.

### 7.4 Error handling
- Runner wraps entire pipeline in `try/except`; prints traceback and emits `type: error` + `type: done`.
- Exceptions inside `asyncio.gather(..., return_exceptions=True)` in the streaming runner are swallowed (not re-raised), which means partial failures are hidden.
- The non-streaming runner does **not** use `return_exceptions=True`, so one failing agent crashes the entire job.
- API returns `{"error": "..."}` strings rather than HTTP status codes (`404`, `500`).

---

## 8. Important Features

### 8.1 Streaming orchestration

**How it works:** A global `streams = {}` dict holds per-job `asyncio.Queue` instances. The runner puts progress events; `/stream` and `/ws` read from the queue and push to the client.

**Files:** `app/stream.py`, `app/api/api.py`, `app/api/routes/runner.py`.

**Data flow:**
```
runner.put({type, stage, message})
  ▼
streams[job_id]
  ▼
/event_generator/websocket consumer
  ▼
client
```

**Why this approach:** SSE/WebSocket gives real-time feedback during multi-step, multi-second LLM and data-retrieval calls.

**Possible interview questions:**
- What happens if a client connects after the job has finished? → `/ws` returns an error after 5s; `/stream` creates a new empty queue and hangs.
- How would you scale this across multiple workers? → Cannot with in-memory queues. Need Redis, RMQ, or NATS-backed pub/sub.

### 8.2 Intent routing and ticker resolution

**How it works:**
- `intent_router.py` instantiates `Agent(name="Router_Agent", instructions=..., output_type=RouteAgentResponse, model="gpt-4o-mini")`.
- `Runner.run(router_agent, task, max_turns=3)` returns a Pydantic `RouteAgentResponse` containing `agents` and `companies`.
- Each company is mapped to a Yahoo Finance symbol via `resolve_ticker`.

**Files:** `app/agent_router/intent_router.py`.

**Why this approach:** Using OpenAI Agents SDK handles prompt parsing and structured output automatically.

**Weakness:** The instruction hard-codes `Always have both the agents.`, so even a pure news query will trigger the quant agent.

### 8.3 Quantitative analysis

**How it works:**
- `QuantAgent.run` iterates over `state.ticker`.
- `quant_function.analyze_company` calls `yfinance` synchronously but is wrapped with `asyncio.to_thread`.
- Computes:
  - Gross margin quarterly + z-score
  - Revenue growth QoQ/YoY
  - Operating margin + z-score
  - ROE / ROA from `ticker.info`
  - FCF margin from cash flow / income alignment
- Returns `{ summary, details }`.

**Files:** `app/agents/quant_agent.py`, `app/utils/quant_data/quant_function.py`.

**Why this approach:** Code computes deterministic metrics, so numbers are factual; the LLM only interprets them, reducing hallucination.

**Possible interview questions:**
- How do you handle missing data? → `_safe_df`, `_safe_series`, `_metric_error` return structured error objects.
- Why `asyncio.to_thread`? → `yfinance` is CPU/IO-blocking; offloading keeps the event loop responsive.

### 8.4 News filtering

**How it works:**
- `NewsAgent` fetches all tickers concurrently.
- `finnub_news_filter.py` fetches 180 days of news from Finnhub.
- Layers: time filter → category filter (`company`, `earnings`, `merger`) → keyword filter → source filter (Reuters, Bloomberg, WSJ, CNBC, Financial Times) → dedupe → event classification (`earnings`, `m&a`, `guidance`, `regulatory`, `other`).

**Files:** `app/agents/news_agent.py`, `app/utils/news_filter/finnub_news_filter.py`.

**Why this approach:** Reduces noisy news to financially relevant, trustworthy events before synthesis.

**Weakness:** `filter_by_source` after `filter_by_keywords` means a relevant keyword article from a non-trusted source is dropped. For many small-cap stocks, trusted-source coverage is sparse.

### 8.5 Structured report synthesis

**How it works:**
- `Synthesizer` builds a prompt with system instructions and JSON schema hint.
- Calls `generate_structured_report(system, payload, retries=2)`.
- `report_structured_ouptut.py` uses `client.chat.completions.parse(model=gpt-4o-mini, response_format=ReportSchema)` (for OpenAI provider) or `client.chat.completions.create(...)` for others.
- Retries on JSON decode / dataclass validation errors, appending the error to the system prompt.

**Files:** `app/agents/synthesizer_agent.py`, `app/utils/report_structured_ouptut.py`.

**Why this approach:** Structured output forces the LLM to return machine-readable JSON matching a strict schema, enabling downstream rendering.

**Weakness:** If using a non-OpenAI provider, `chat` does not attach `response_format`; it only passes `tools=[]`. So the structured output path relies on plain JSON-instruction following for Together/Gemini/OpenRouter, which is less reliable.

### 8.6 Follow-up conversation

**How it works:**
- `ConversationAgent` loads persisted state JSON.
- Sends `context`, `memory`, and `question` to the LLM.
- Updates a bounded rolling memory string (1200-char hard cap) and schedules async persistence with `asyncio.create_task`.

**Files:** `app/agents/conversation_agent.py`.

**Why this approach:** Keeps context small and cost-controlled.

**Weakness:** Truncating by character count is not token-aware and can cut prompts mid-message. No semantic memory or vector retrieval.

---

## 9. Design Decisions

### 9.1 Multi-provider LLM abstraction
- **Decision:** A custom `llm.py` with `set_provider`, `get_provider`, `MODEL_MAP`, and per-provider client factories.
- **Why:** Allows switching between OpenAI, Together, OpenRouter, Gemini without changing agent code.
- **Trade-off:** The abstraction leaks for structured output: only OpenAI path uses `response_format=ReportSchema`; other providers receive no schema constraint.
- **Alternative:** Use a unified client like `openai` with base_url for all providers and normalize structured output via `instructor` or identical JSON mode parameters.

### 9.2 In-memory state + JSON files
- **Decision:** Use a global `STATE` dict and write JSON snapshots to disk.
- **Why:** Simple, requires no DB setup, works for single-process demos.
- **Trade-off:** Not durable across restarts or horizontally scalable.
- **Alternative:** Redis job store + SQLite/PostgreSQL persistence + message broker.

### 9.3 Asyncio queues for streaming
- **Decision:** Each job owns an `asyncio.Queue` in a global dict.
- **Why:** FastAPI-native, no extra infra.
- **Trade-off:** Memory leak risk if clients disconnect and queues are not cleaned up; cannot survive restart; cannot scale past one process.
- **Alternative:** Redis Streams / Server-Sent Events with a durable event log.

### 9.4 Deterministic metrics in code + LLM synthesis
- **Decision:** Code computes financial metrics; LLM only synthesizes and reasons.
- **Why:** Prevents hallucinated numbers; reduces liability.
- **Trade-off:** Limits analysis to the metrics explicitly coded; the LLM cannot ask follow-up questions or compute custom ratios not in code.
- **Alternative:** Tool-calling agent that dynamically invokes a calculator when needed.

### 9.5 yfinance + Finnhub free APIs
- **Decision:** Free, unauthenticated market data sources.
- **Why:** No paid data provider needed for a demo/POC.
- **Trade-off:** Rate limits, data reliability, no SLAs, no real-time prices, inconsistent international ticker coverage.
- **Alternative:** Bloomberg, Refinitiv, Polygon.io, IEX Cloud, or Alpha Vantage.

### 9.6 Hard-coded max turns for router
- **Decision:** `Runner.run(router_agent, task, max_turns=3)`.
- **Why:** Prevents runaway agent loops.
- **Trade-off:** Complex routing queries might need more turns; 3 is arbitrary.
- **Alternative:** Make `max_turns` configurable or let the router emit a final answer plus tool calls with a fixed budget.

---

## 10. Performance

### 10.1 Bottlenecks
1. **Synchronous `yfinance` calls** per ticker are offloaded with `asyncio.to_thread`, but each call still blocks a threadpool worker for seconds.
2. **LLM calls are sequential** for routing and synthesis; there is no batching.
3. **JSON I/O** is synchronous but wrapped in `asyncio.to_thread`. For high throughput, the GIL and disk contention can matter.
4. **Global `STATE` dict** has no eviction; finished jobs are cleaned up in streaming runner but not in the non-streaming runner (`app/main.py` leaks memory).
5. **No caching** for repeated tickers or repeated news fetches across jobs.

### 10.2 Optimizations already present
- `NewsAgent` fetches tickers concurrently.
- `yfinance` work runs in a thread pool.
- Disk writes run in a thread pool.
- `asyncio.gather(..., return_exceptions=True)` in streaming runner prevents one failed agent from tearing down another.
- News filtering reduces token volume sent to the LLM.

### 10.3 Possible future optimizations
- Add async HTTP cache (`aiocache` or HTTP-level `Cache-Control`) for Finnhub/Yahoo calls.
- Prefetch/populate a ticker → company cache and company → ticker cache.
- Use a real task queue (Celery/ARQ/RQ) with retries and concurrency limits.
- Batch LLM synthesis across similar jobs or use cheaper models for routing.
- Replace in-memory dict with Redis-backed job state to release memory and survive restarts.

---

## 11. Security

### 11.1 Existing security measures
- CORS allows all origins (not a security measure; actually a weakening).
- Job IDs are UUIDs, which are hard to guess.
- `conversation_memory` has a 1200-character cap.
- `filter_by_time` rejects stale news; `filter_by_category` and `filter_by_source` reduce untrusted input.
- `Synthesizer` prompt explicitly instructs the model not to hallucinate numbers and to use only provided data.

### 11.2 Weaknesses (critical)
1. **`.env` file with real API keys is present in the working tree.**  
   Files: `.env` contains `OPENAI_API_KEY`, `GEMINI_API_KEY`, `OPENROUTER_API_KEY`, `TOGETHER_API_KEY`, `FINNHUB_API_KEY`.  
   This is the single biggest risk. Keys must be rotated immediately and `.env` must be added to `.gitignore` and committed as removed from history.
2. **No authentication or authorization** — anyone can consume expensive LLM calls and external API quota.
3. **No input validation/escaping** — query is sent directly to LLM; prompt injection is possible.
4. **No rate limiting** — attackers can start unlimited jobs.
5. **CORS `allow_origins=["*"]`** allows any website to call the API from a browser.
6. **Local file paths exposed** via report/state endpoints; path traversal is unlikely because the filename is a UUID, but it is still filesystem-surface exposure.
7. **No logging / audit trail** of who ran what query.
8. **No HTTPS enforcement** in development; production needs TLS termination.
9. **Runner prints full metrics to stdout** (`print(metrics)`), potentially leaking sensitive data in logs.
10. **LLM outputs are trusted** and returned without content policy checks.

### 11.3 Improvements
- Rotate all keys; move secrets to environment or a secret manager; remove `.env` from git history.
- Add API-key or OAuth2 authentication with FastAPI dependencies.
- Add rate limiting (`slowapi` or middleware).
- Restrict CORS to known frontend origins.
- Add input length limits and output content filtering.
- Use structured logging instead of `print`.
- Validate and sanitize all path parameters before constructing filesystem paths.

---

## 12. Deployment

### 12.1 What is actually present
- Python project with `pyproject.toml` and `uv.lock`.
- `uv` for dependency resolution.
- `frontend.html` static file for local demo.

### 12.2 What is missing
- **Dockerfile / docker-compose.yml**
- **Nginx / reverse proxy config**
- **CI/CD pipeline** (GitHub Actions, GitLab CI, etc.)
- **Production ASGI server config** (e.g. `gunicorn` with `uvicorn` workers is declared unused in `requirements.txt`)
- **Environment-specific settings management** (no `config.py`, no Pydantic Settings)
- **Health check / liveness / readiness endpoints**
- **Database / Redis provisioning scripts**

### 12.3 How you would deploy today
1. Move secrets to env vars / secret manager and remove `.env` from repo.
2. Add a `Dockerfile` based on `python:3.12-slim` using `uv` to install from `pyproject.toml`.
3. Add `docker-compose.yml` with the FastAPI service and optionally Redis/Postgres.
4. Place Uvicorn behind an Nginx reverse proxy with TLS.
5. Add a production `gunicorn` command with multiple `uvicorn` workers, keeping in mind that in-memory `STATE`/`streams` will not be shared across workers.
6. Add a real job queue (Redis + rq/celery) before scaling horizontally.

---

## 13. Code Quality

### 13.1 Good practices followed
- Async FastAPI endpoints and async runner.
- Deterministic financial metrics separated from LLM reasoning.
- Structured output with retries for robustness.
- Concurrent news fetching per ticker.
- Errors wrapped in structured objects (`_metric_error`) rather than crashing.
- Rollback memory cap in `ConversationAgent` to bound token use.
- Type hints on dataclass fields and many function signatures.
- `asyncio.to_thread` to avoid blocking the event loop.
- Centralized LLM client factory (`app/utils/llm.py`).

### 13.2 Code smells
1. **README is aspirational and out of sync** with actual code (mentions config.py, MCP, UI, critic, logger, tests, all missing).
2. **Dead imports/files:** `test/test.py` imports `fetch_ticker_data` and `excel_export` modules that do not exist in `app/`; `FINNHUB_API_KEY` duplicated in code and tests.
3. **`run_agent_job` vs `run_agent_job_nostream` duplication** — shared orchestration logic should be refactored into one function with a `stream: Queue | None` parameter.
4. **Global mutable state** (`STATE`, `streams`) makes testing and horizontal scaling hard.
5. **`if state_id not in streams: streams[state_id] = asyncio.Queue()` in `/run` and `/stream`** can create orphan queues.
6. **Silent exception swallowing** in streaming agent gather; partial failures are invisible to the client except possibly missing data.
7. **Hard-coded constants** scattered: `MAX_DAYS=180`, `max_wait=5`, `MAX_CHARS=1200`, `120000ms` default shell timeout, `data_freshness_days=180`.
8. **Inconsistent error schema** (`{"error": "..."}` strings instead of HTTP exceptions).
9. **`conversation_agent` schedules persistence with `asyncio.create_task` but does not await it** — failure to save is silent.
10. **`app/main.py` hard-codes the query** `"Evaluate Walmart financial performance and outlook."`; not a useful CLI in production.
11. **`set_provider` global flag** is not thread-safe; concurrent requests could race.
12. **`state.status = "done"` in non-streaming runner** sets attribute `status` which does not exist on `AgentState`; streaming runner correctly uses `state.state = "Finalizing"`.

### 13.3 Refactoring suggestions
- Introduce Pydantic Settings (`pydantic-settings`) to load env vars with validation.
- Extract a single `run_pipeline(state_id, query, queue=None)` function.
- Replace globals with injected state manager and stream publisher interfaces.
- Add a `models.py` for API request/response schemas.
- Add unit tests with mocked `yfinance`, Finnhub, and LLM responses.
- Use Python `logging` instead of `print`.
- Move constants to a `config.py`.

---

## 14. Resume Explanation

### 14.1 Two-minute pitch

> “I built a financial analysis AI agent in Python and FastAPI. You send a natural-language query like ‘Evaluate Apple vs Microsoft,’ and the system resolves the companies to tickers, fetches Yahoo Finance fundamentals and recent Finnhub news, computes five standardized financial metrics in code, and then uses an LLM to synthesize a structured JSON report with per-company scores, rationales, outlooks, and confidence. The whole pipeline is streamed live to the client via Server-Sent Events or WebSocket, and there is a follow-up Q&A agent for digging into the persisted report.”

### 14.2 Five-minute pitch

> “This project is an end-to-end financial analysis backend built with FastAPI and an async agent architecture. The user submits a query through a REST endpoint or a small HTML demo. The backend creates a UUID job, initializes a state object, and uses the OpenAI Agents SDK to route the query to two specialized sub-agents — a quant agent and a news agent — while resolving company names to Yahoo tickers.
>
> The quant agent pulls quarterly income statements and cash flows from Yahoo Finance and computes deterministic metrics such as gross margin, revenue growth, operating margin, ROE/ROA, and free-cash-flow margin, including z-scores to flag anomalies. The news agent concurrently fetches 180 days of Finnhub news, filters by category and trusted sources, and classifies events like earnings, M&A, guidance, and regulatory filings.
>
> Both agents write their results into a shared state, and a synthesizer agent prompts an LLM with the raw JSON data plus a strict output schema to produce a final structured report. This separation of concerns — code computes numbers, LLM interprets them — is deliberate to reduce hallucination.
>
> Progress is pushed to the client over SSE or WebSocket, and the final report plus full state are persisted as JSON. A conversation agent then lets users ask follow-up questions grounded in the saved context, using a bounded rolling memory to keep token usage low.
>
> I used `uv` for dependency management, `aiohttp` for the news client, and wrote a small multi-provider LLM wrapper supporting OpenAI, Together, Gemini, and OpenRouter. If I were to take this to production, I would add authentication, swap JSON files for Postgres/Redis, containerize with Docker, and move the worker queue out of process so it scales horizontally.”

### Business- orientend Pitch
This project is an AI-powered financial analysis platform that helps users analyze a public company by combining quantitative financial metrics with recent news into a single structured report. Instead of manually reading financial statements and dozens of news articles, a user simply enters a company name, and the system automatically gathers the data, analyzes it, and generates an AI-assisted investment summary. The goal was to combine deterministic financial calculations with LLM reasoning while minimizing hallucinations.

I built the backend using FastAPI with an asynchronous multi-agent architecture based on the OpenAI Agents SDK. Users submit a company name through either a REST API or a small HTML demo. The backend creates a unique job ID, initializes a shared state object, resolves the company name to its Yahoo Finance ticker, and orchestrates multiple specialized agents to process the request concurrently.

The system consists of two primary analysis agents. The quantitative agent retrieves quarterly financial statements and cash flow data from Yahoo Finance and computes financial metrics such as revenue growth, gross margin, operating margin, ROE, ROA, and free cash flow margin. It also calculates z-scores to identify unusual trends or potential anomalies. Since these values are computed programmatically rather than generated by an LLM, the numerical analysis remains deterministic and reliable.

In parallel, the news agent fetches approximately 180 days of company news from Finnhub using asynchronous HTTP requests with aiohttp. It filters articles based on trusted publishers and relevant categories, then classifies important business events such as earnings releases, mergers and acquisitions, guidance updates, regulatory filings, and other significant developments.

Both agents write their outputs into a shared state object. A synthesizer agent then takes the structured financial metrics and categorized news, along with a strict output schema, and prompts an LLM to generate a final investment report. This architecture intentionally separates responsibilities—traditional code performs all numerical computation and data processing, while the LLM focuses only on interpretation and summarization. This significantly reduces the likelihood of hallucinated financial values.

Throughout the analysis, progress updates are streamed back to the client using Server-Sent Events (SSE) or WebSockets, allowing users to see each stage of the pipeline in real time. Once processing completes, both the generated report and the complete workflow state are stored as JSON files. I also implemented a conversation agent that enables users to ask follow-up questions about the analysis. Instead of reprocessing the entire pipeline, it uses the previously saved report and a bounded rolling conversation history to provide contextual answers while keeping token usage efficient.

To keep the project modular, I used uv for dependency management and built a lightweight abstraction layer that supports multiple LLM providers, including OpenAI, Together AI, Gemini, and OpenRouter, making it easy to switch models without changing the application logic.

For production readiness, I would replace JSON persistence with PostgreSQL for structured data and Redis for transient state and caching, add authentication and authorization, package the services with Docker, and move long-running analysis jobs into dedicated background workers or a distributed queue so the system can scale horizontally under higher workloads.

---

## 15. Interview Questions

### 15.1 Easy (30)

1. What is the entry point of the FastAPI application?
2. Which web framework is used?
3. What ASGI server would run this app?
4. What does `POST /run` return?
5. How is a job id generated?
6. Name two sub-agents the router can dispatch to.
7. Which library fetches financial fundamentals?
8. Which API provides news data?
9. What is the default LLM provider?
10. What model does the router agent use?
11. What is the purpose of `conversation_memory`?
12. Where are reports saved on disk?
13. What file defines `AgentState`?
14. What file defines `ReportSchema`?
15. How does `QuantAgent` avoid blocking the event loop?
16. How does `NewsAgent` fetch multiple tickers?
17. What streaming protocols are supported?
18. What is the role of `app/stream.py`?
19. What does `generate_structured_report` do on failure?
20. How many retries does the report attempt before raising `RuntimeError`?
21. What is the purpose of `intent_router.resolve_ticker`?
22. What news categories are allowed after filtering?
23. What trusted news sources are hard-coded?
24. What metric compares current revenue with the same quarter last year?
25. What does `fcf_margin` measure?
26. What are the possible values for `confidence` in the report?
27. What are the possible values for `outlook`?
28. What is the `data_freshness_days` value set in the initial context?
29. Which test file contains the Excel export helper?
30. Which package manager is used (look at `uv.lock`)?

### 15.2 Medium (30)

1. Why is `asyncio.to_thread` used around `yfinance` calls?
2. What is the risk of the global `streams` dictionary?
3. How would you make the system survive a server restart mid-job?
4. Why does the router use OpenAI Agents `Runner.run` instead of a simple regex or LLM JSON parse?
5. Explain the difference between `AgentState` and the persisted `temp_states/{id}.json`.
6. What happens if `GET /stream/{job_id}` is called for a job that never existed?
7. How does the system handle a missing ticker symbol from Yahoo?
8. What is the impact of `allow_origins=["*"]` in production?
9. Why is `filter_by_source` applied after `filter_by_keywords`? Is this order ideal?
10. How could a malicious user abuse `POST /run`?
11. What data structure maps `companies` to `tickers`? What is its fragility?
12. Why does the streaming runner use `return_exceptions=True` while the non-streaming runner does not?
13. How does `ConversationAgent` keep memory bounded?
14. What limitation exists when using a non-OpenAI LLM provider for structured output?
15. What is the difference between `state.draft_report` and `state.conversation_context`?
16. Why does `run_agent_job_nostream` end by reading and printing `state.draft_report`?
17. What scenario would cause the WebSocket endpoint to send `"Job not found or timed out"`?
18. How would you add a third sub-agent (e.g., a macro-economics agent) to the pipeline?
19. What is the advantage of computing metrics in Python instead of asking the LLM to compute them?
20. Why is `.env` present in `.gitignore` but still a security concern in this repo?
21. What would happen if two requests called `set_provider("openai")` and `set_provider("together")` concurrently?
22. How does `quant_function.analyze_fcf_margin` align FCF and revenue series?
23. Why does the synthesizer append the prior error to the system prompt on retry?
24. What is the significance of `X-Accel-Buffering: no` in the SSE headers?
25. How would you rate-limit job creation?
26. Why might `companies` and `ticker` get out of sync?
27. What is the purpose of the `SCHEMA_HINT` dictionary in `synthesizer_agent.py`?
28. How would you test `QuantAgent` without making real Yahoo Finance calls?
29. Why does `run_agent_job` delete in-memory state in `finally` while `run_agent_job_nostream` does not?
30. What is the SQLite/Redis config in `.env` used for? Is it used in code?

### 15.3 Hard (30)

1. Design a production deployment for this application with horizontal scaling; how would you keep the streaming contract intact?
2. How would you prevent prompt injection in the user query that reaches the router and synthesizer?
3. The system currently produces one report per job. How would you support recurring scheduled reports with historical diffing?
4. Propose a schema for PostgreSQL that replaces the JSON files while preserving the same report/state queries.
5. How would you implement user authentication without adding a frontend? Compare API-key vs OAuth2 pros/cons.
6. Given the lack of rate limiting, derive a token-bucket or sliding-window rate limiter design suitable for FastAPI.
7. The quant module and news module hit external free APIs. Design a caching layer with TTL and stale-while-revalidate semantics.
8. How would you add asynchronous “human-in-the-loop” approval before the synthesizer runs?
9. Explain the concurrency model of `asyncio.gather` with `return_exceptions=True` and what happens to exceptions at the runner level.
10. Design a schema validation strategy that works uniformly across OpenAI, Together, Gemini, and OpenRouter structured outputs.
11. How would you detect and correct drift between parallel `companies` and `ticker` lists?
12. The news pipeline drops non-trusted sources. How would you measure and mitigate recall loss for small-cap stocks?
13. Given that `state.conversation_context` mixes mutable and immutable data, design a cleaner domain model.
14. How would you make `ConversationAgent` maintain conversational threads across multiple sessions/devices for the same user?
15. The report schema requires `List[CompanyScore]` but scores are subjective. How would you add reproducibility and explainability metadata?
16. How would you audit every LLM call, external API call, and state mutation for compliance?
17. Propose a strategy to gracefully handle partial agent failures: e.g., news succeeds but quant fails.
18. How would you implement a “share report” feature without allowing arbitrary users to read every report UUID?
19. Describe how you would migrate from in-memory `STATE` to Redis while keeping the runner code testable.
20. Yahoo Finance data can be inaccurate. How would you add confidence levels or alternative data-source fallbacks per metric?
21. What data retention policy would you apply to `temp_states/` and `reports/`? Implement an archival/cleanup job.
22. How would you shard or queue jobs so that heavy `yfinance` fetching does not starve chat requests?
23. Design a fallback for when the LLM structured output fails all retries.
24. How would you implement CI/CD with automated tests for this project using mocked LLM and finance APIs?
25. Propose a modular plugin architecture so new sub-agents can be added by dropping in a file.
26. How would you handle timezone correctness for the Finnhub unix-timestamp news filtering in a globally deployed service?
27. Design a cost-tracking module that estimates spend per job (LLM + external APIs).
28. How would you add end-to-end tracing (e.g., OpenTelemetry) across FastAPI, agents, and LLM calls?
29. If this system becomes a paid product, how would you implement per-user quotas and usage-based billing?
30. How would you refactor the orchestrator to support both streaming and non-streaming modes with no code duplication?

---

## 16. Deep Dive Questions (Why questions an experienced interviewer may ask)

### Architecture
- “You use `asyncio.Queue` stored in a global dict. Walk me through why this breaks when you add a second Uvicorn worker, and what you would replace it with.”
- “Why did you choose to compute metrics in Python code rather than giving the LLM raw financial statements and asking it to calculate?”
- “The router always forces both agents. Why not let the LLM pick one? What would you lose or gain?”
- “What is the purpose of `conversation_context`? Why not just store raw `financial_metrics` and `news_events` and pass them later?”
- “If I open `/stream/{job_id}` after the job completed, what happens and why?”

### Scalability
- “Your state is in memory. Sketch the first change you would make to run this on Kubernetes with 3 replicas.”
- “`yfinance` is synchronous and runs in `asyncio.to_thread`. How many concurrent jobs can you run before thread exhaustion becomes a problem?”
- “You have no backpressure. How would you limit the number of in-progress jobs?”

### Security
- “I see `.env` is in your repo with real API keys. Walk me through the exact remediation steps, including git history.”
- “There is no auth. If you had to add it in one hour, what would you do and what would you defer?”
- “How does CORS `allow_origins=["*"]` interact with the absence of authentication?”

### Database
- “`.env` mentions SQLite and Redis, but the code uses JSON files. Why the mismatch, and what migration plan would you propose?”
- “Company names and tickers are stored in two parallel lists. What bugs can that cause, and how would you model it in SQL?”

### LLM / Agents
- “What happens if the LLM returns valid JSON but with a score outside 0–100? Where is that enforced?”
- “You rely on `response_format=ReportSchema` for OpenAI but not for other providers. Why, and what would a provider-agnostic solution look like?”
- “The synthesizer prompt tells the model not to hallucinate. Is that sufficient? Why or why not?”

### Design decisions
- “Why did you choose SSE and WebSocket instead of long polling or GraphQL subscriptions?”
- “Why is there both `store.py` (memory) and `persist_state.py` (disk)? What consistency guarantees exist between them?”

---

## 17. Improvements That Would Impress Interviewers

1. **Replace in-memory state/files with Postgres + Redis** — durable, queryable, multi-user.
2. **Add full authentication & authorization** — OAuth2/API keys + per-user report scoping.
3. **Introduce a real task queue** — Celery/ARQ/RQ + result backend; jobs survive restarts.
4. **Implement idempotent retries with exponential backoff** for external API calls.
5. **Add a caching tier** — Redis for ticker info, news, and LLM responses.
6. **Add observability** — structured logging, OpenTelemetry, metrics, dashboards.
7. **Build a proper frontend** — React/Vue with report visualization (charts, tables).
8. **Add a “critic/validator” agent** — cross-check report claims against source data.
9. **Support multi-ticker comparison reports** natively with relative rankings.
10. **Add export formats** — PDF, Excel, Markdown beyond JSON.
11. **Implement streaming with Server-Sent Events over Redis pub/sub** for horizontal scaling.
12. **Add cost and token tracking** per job and per user.
13. **Introduce Pydantic request/response models** and consistent HTTP error handling.
14. **Add unit/integration tests with mocked LLM/finance APIs**.
15. **Containerize with Docker + docker-compose + CI/CD via GitHub Actions**.
16. **Add a Settings management layer** (`pydantic-settings`) instead of scattered `os.getenv` calls.
17. **Use a vector store** for long-term conversation memory and semantic search across reports.
18. **Add data-source fallback chains** (Yahoo → Polygon → Alpha Vantage).
19. **Implement human-in-the-loop approval** for high-stakes final reports.
20. **Add rate limiting and abuse detection** at the API gateway.

---

## 18. Weak Areas & How to Defend or Improve Them

### 18.1 No authentication
- **Criticism:** “Any public endpoint can spend my OpenAI credits.”
- **Defense:** “This is intentionally a local demo/POC. The next milestone is API-key auth.”
- **Improve:** Add FastAPI dependency `get_current_user`, store API keys hashed in DB, gate routes.

### 18.2 Secrets in `.env` committed
- **Criticism:** “Your API keys are in source control.”
- **Defense:** “Acknowledged — these are development keys and will be rotated. In production we use a secrets manager.”
- **Improve:** Immediately rotate keys, `git rm --cached .env`, add `.env` to `.gitignore`, and consider BFG/git-filter-repo to purge history.

### 18.3 In-memory state
- **Criticism:** “State is not durable across restarts.”
- **Defense:** “For a single-process proof of concept, in-memory dict + JSON snapshots is fastest to iterate; production requires Redis/DB.”
- **Improve:** Swap `store.py` for a `StateManager` interface backed by Redis/Postgres.

### 18.4 README does not match code
- **Criticism:** “You claim to have tests, MCP server, config, critic, etc.”
- **Defense:** “The README was drafted early and reflects the planned architecture; the implemented backend differs. I should update the README or remove unbuilt sections.”
- **Improve:** Rewrite README to match current code or implement missing pieces.

### 18.5 No test suite
- **Criticism:** “There are no real tests.”
- **Defense:** “The `test/` folder contains exploratory scripts. I would add pytest with mocked dependencies before shipping.”
- **Improve:** Add `tests/` with fixtures for `yfinance`, Finnhub, and LLM responses; use `pytest-asyncio`.

### 18.6 External API reliability
- **Criticism:** “Yahoo Finance may ban your IP; Finnhub is free-tier and unreliable.”
- **Defense:** “These are free-tier APIs ideal for POC; production would use paid providers and a fallback chain.”
- **Improve:** Add retries, circuit breakers, and multiple data-source fallbacks.

### 18.7 No rate limiting
- **Criticism:** “Anyone can create unlimited jobs.”
- **Defense:** “Rate limiting and quotas are in the production backlog.”
- **Improve:** Use `slowapi` or implement token-bucket middleware keyed by user/API key.

### 18.8 CORS wide open
- **Criticism:** “Any website can call your backend from the browser.”
- **Defense:** “Open CORS is for local development with the static HTML file; production restricts origins.”
- **Improve:** Set `allow_origins` from environment; default to empty list.

### 18.9 Silent exception swallowing in streaming gather
- **Criticism:** “If the quant agent fails, the user just gets a partial report with no warning.”
- **Defense:** “The design prioritizes partial success; we would add aggregated per-agent status and explicit failure messages.”
- **Improve:** Store per-agent `error` fields in `AgentState` and surface them in the result event.

### 18.10 Hard-coded constants everywhere
- **Criticism:** “Configuration is scattered.”
- **Defense:** “Constants are easy to centralize once the domain stabilizes; I would move them to a Pydantic Settings `config.py`.”
- **Improve:** Create `app/config.py` with `class Settings(BaseSettings)`.

---

## Final Notes

- **Be honest in interviews:** This is a strong proof of concept with clear productionization path. Do not oversell missing components (tests, auth, DB, Docker) as implemented.
- **Lead with strengths:** Async architecture, structured LLM output, separation of deterministic metrics from LLM reasoning, concurrent agents, multi-provider LLM abstraction, streaming UX.
- **Acknowledge gaps candidly:** No auth, no DB, no tests, no Docker, no CI/CD, and the README is aspirational. For each gap, have a concrete fix and trade-off analysis ready.

Good luck with your interviews!
