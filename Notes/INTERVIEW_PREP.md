# Financial Analysis Agent — Comprehensive Interview Preparation


## 1. Project Overview

### 1.1 What problem does this project solve?
The project is a single-user financial analysis copilot. Given a free-text query such as *“Evaluate Walmart financial performance and outlook”*, the system automatically:

1. Resolves which companies are being discussed.
2. Maps company names to stock tickers using Yahoo Finance search.
3. Pulls quantitative financial data (income, cash flow, profitability ratios) from `yfinance`.
4. Pulls recent structured business news from Finnhub and filters it for relevance.
5. Runs 13 deterministic metrics in code (gross/operating/net margins, revenue growth QoQ/YoY, ROE/ROA, FCF margin, R&D intensity, SG&A ratio, current/quick ratios, net debt/equity, interest coverage, valuation multiples) and then uses the LLM to produce a concise "Financial Highlights" summary per company.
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
│  - CORS restricted to known origins                     │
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
│  5. Persist state + report to Redis (Upstash)             │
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
| Persisted state + reports | `app/persistence/` (`api.py`, `redis_store.py`), `app/schemas/` | Yes (Redis/Upstash with TTL) |
| Follow-up chat | `app/agents/conversation_agent.py` | Yes |
| Static demo UI | `frontend.html` | No (removed; UI lives at finsight-ai.xyz) |
| Authentication / authorization | — | **No** |
| Redis-based storage (Upstash) | `app/utils/redis_upstash.py`, `app/persistence/` | Yes (`state:{id}` 24h TTL, `report:{id}` 7d TTL) |
| Push notifications | `app/utils/notif.py` | Yes (Pushover on job start/success/failure) |
| Deployment | `Dockerfile`, `fly.toml`, `.dockerignore` | Yes (Fly.io, single machine) |
| SQLite / local `REDIS_URL` | — | **No** (dead env vars; `UPSTASH_REDIS_URL` is the live one) |
| MCP server / indicators server / CLI / Streamlit UI / Critic / Logger / `app/config.py` | — | **Not implemented** (mentioned in README) |
| CI/CD / Nginx / docker-compose | — | **Not implemented** |

### 1.4 End-to-end request flow

1. Client calls `POST /run?query=Evaluate Apple`.
2. API creates a `uuid4` job id, creates an `asyncio.Queue`, fires a Pushover notification (`notify("FinsightAI Used", ...)`), and launches `run_agent_job(job_id, query)` as a background `asyncio.create_task`.
3. API immediately returns `{ "job_id": <uuid> }`.
4. Client opens `GET /stream/{job_id}` (SSE) or `WebSocket /ws/{job_id}`.
5. Runner initializes `AgentState` (with a `conversation_context` dict holding `meta`/`companies`/`financial_metrics`/`news_events`/`analyst_judgements`) and immediately persists it to Redis via `save_state`.
6. Runner calls the `intent_router`, which uses the OpenAI Agents SDK (`Runner.run`) with `gpt-4o-mini` to extract companies and decide which sub-agents to run.
7. Router resolves each company to a ticker via Yahoo Finance search (fallback: uppercased company name).
8. If `quant` is selected, `QuantAgent` fetches `yfinance` quarterly data, computes 13 metrics, and runs an LLM "Financial Highlights" summary.
9. If `news` is selected, `NewsAgent` concurrently fetches Finnhub news for every ticker and applies layered filters, classification, ranking, and an LLM "AI News Insights" summary.
10. `SynthesizerAgent` invokes the configured LLM with the aggregated financials + events as JSON, asking for a strict `ReportSchema` structured output; the response is hydrated and normalized in code (score clamping, sorting, outlook derivation).
11. Runner finalizes state, saves the report to Redis (`report:{job_id}`, 7-day TTL), deletes the job state, sends `type: done` over the stream, and fires a success Pushover notification.
12. Client can later `GET /report/{job_id}`, `GET /state/{job_id}` (both served from Redis), or `GET /chat/{job_id}?query=...`.

---

## 2. Tech Stack

### 2.1 Direct dependencies (`pyproject.toml`)

| Dependency | Version (locked) | Why it is used / chosen | Trade-off |
|---|---|---|---|
| **FastAPI** | 0.128.8 | Web framework for async HTTP + SSE/WebSocket endpoints. Chosen over Flask/Django because the whole pipeline is `async` and FastAPI has native support for `asyncio`, auto-validation, and `StreamingResponse`. | Heavier learning curve than Flask; async ecosystem requires care with blocking I/O. |
| **uvicorn** | 0.40.0 | ASGI server to run FastAPI. Standard pairing. | Requires reverse proxy for production. |
| **aiohttp** | 3.13.3 | Async HTTP client used inside the Finnhub news module. Chosen to keep news fetching non-blocking. | Could be replaced by `httpx`, which is already a transitive dependency of FastAPI/OpenAI/Together. |
| **openai** | 2.20.0 | Official SDK for OpenAI chat completions; used via `client.chat.completions.create/parse`. | Tied to OpenAI API format. |
| **openai-agents** | 0.9.0 | Provides the `agents.Agent` and `agents.Runner` API for the intent router. Used to get structured `RouteAgentResponse` with built-in execution loop. | Adds a layer of abstraction; tight coupling to OpenAI Agents SDK. |
| **together** | 2.1.1 | Together AI SDK for an alternative LLM provider. | Only instantiated when provider is `together`; otherwise unused. |
| **finnhub-python** | 2.4.27 | Official Finnhub client. Present as dependency, but actual news code uses direct `aiohttp` calls. | Dead dependency for runtime path; used only in `test/test3.py` and `test4.py`. |
| **yfinance** | 1.1.0 | Free Yahoo Finance data scraping library. Chosen because it gives income statements, cash flows, and `ticker.info` without paid API credentials. | Yahoo can rate-limit or block; data quality/availability is not guaranteed for all tickers. |
| **pydantic** | 2.12.5 | Validation. Used for `RouteAgentResponse` and as a transitive dep of FastAPI/openai. | None significant. |
| **python-dotenv** | 1.2.1 | Loads `.env` in `app/utils/llm.py`, `finnub_news_filter.py`, `notif.py`, and `redis_upstash.py`. | Ok for local dev, but `.env` is currently committed with real secrets. |
| **openpyxl** | 3.1.5 | Excel export. Used only in `test/excel_export.py`. | Not part of production runtime. |
| **redis** | >=5.0.1 | Async Redis client (`redis.asyncio`) for the persistence layer; connects to Upstash Redis. | Requires an external Redis; single `lru_cache`d client shared process-wide. |
| **pydantic-settings** | 2.12.0 | `BaseSettings` config class in `app/utils/redis_upstash.py` loading `UPSTASH_REDIS_URL` from `.env`. | Only settings class in the codebase; no central `config.py`. |
| **requests** | 2.32.5 | Used synchronously by `app/utils/notif.py` (Pushover). Transitive dep otherwise. | Blocking call made directly inside async endpoints (smell). |

**Default model map** (`app/utils/llm.py` → `MODEL_MAP`): `openai` → `gpt-5`, `together` → `openai/gpt-oss-120b`, `openrouter` → `openai/gpt-oss-120b`, `gemini` → `gemini-3-flash-preview`. The intent **router** always uses `gpt-4o-mini` (hard-coded in `intent_router.py`).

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
- **Virtual environment**: `.venv/` exists on disk (large). `.gitignore` ignores `.venv/`.
- **`.env` secrets in use**: `OPENAI_API_KEY`, `GEMINI_API_KEY`, `OPENROUTER_API_KEY`, `TOGETHER_API_KEY`, `FINNHUB_API_KEY`, `UPSTASH_REDIS_URL`, `PUSHOVER_USER`, `PUSHOVER_TOKEN`. **Dead vars** (never read by code): `DB_TYPE`, `DB_PATH`, `REDIS_URL`, `YFINANCE_API_KEY`, `LOG_LEVEL`, `LOG_FILE`. The `.env` file itself is **tracked in git** despite `.gitignore` listing it — critical flaw.

---

## 3. Folder Structure

```
Financial Analysis Agent - Backend/
├── app/
│   ├── __init__.py                  # Empty
│   ├── main.py                      # CLI entry; hard-coded Walmart query, runs non-streaming job
│   ├── api/
│   │   ├── api.py                   # FastAPI app + routes + CORS + SSE/WebSocket + Pushover notify
│   │   └── routes/
│   │       └── runner.py            # Orchestrates agent jobs (streaming & non-streaming)
│   ├── agent_router/
│   │   └── intent_router.py         # Query → sub-agents (gpt-4o-mini) + company ticker resolution
│   ├── agents/
│   │   ├── quant_agent.py           # yfinance metrics + LLM "Financial Highlights" summary
│   │   ├── news_agent.py            # Concurrent Finnhub news fetcher + LLM "AI News Insights"
│   │   ├── synthesizer_agent.py     # LLM report generation + post-hoc normalization/clamping
│   │   └── conversation_agent.py    # Follow-up Q&A over persisted state
│   ├── schemas/
│   │   ├── schema_state.py          # AgentState dataclass
│   │   ├── schema_report.py         # ReportSchema + nested dataclasses
│   │   └── schema_conversation_context.py  # ConversationContext dataclass (type-only)
│   ├── persistence/
│   │   ├── base.py                  # JSON/dataclass serialization helpers
│   │   ├── api.py                   # save/get/delete state & report facade (Redis-backed)
│   │   └── redis_store.py           # RedisStateStore + RedisReportStore (Upstash, TTL)
│   ├── stream.py                    # Global `streams = {}` dict of asyncio.Queue
│   └── utils/
│       ├── llm.py                   # Multi-provider OpenAI-compatible LLM client (MODEL_MAP)
│       ├── report_structured_ouptut.py  # JSON parse + deep dataclass hydration + retry
│       ├── redis_upstash.py         # pydantic-settings Settings + lru_cache Redis client
│       ├── notif.py                 # Pushover notifications (requests, blocking)
│       ├── news_filter/
│       │   └── finnub_news_filter.py    # Finnhub async fetch + filter/classify/rank pipeline
│       └── quant_data/
│           └── quant_function.py    # 13 deterministic financial metric calculations
├── test/                            # Scratch/experimental scripts (test.py, test2..6, excel_export.py, yahoo_ticker_data_normalizer.py)
├── Notes/notes.md                   # Hand-written sequence diagram (outdated)
├── README.md                        # Out-of-sync aspirational README
├── pyproject.toml                   # Project metadata + deps
├── requirements.txt                 # uv-generated lockfile-style requirements
├── uv.lock                          # uv lockfile
├── Dockerfile                       # Multi-stage python:3.12-slim + uv build
├── fly.toml                         # Fly.io deployment (app finsightai-backend, port 8080, region sin)
├── .dockerignore
├── .env                             # REAL secrets, tracked in git (critical flaw)
└── .gitignore                       # Ignores .env, test/, temp_states/, reports/, frontend.html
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
SynthesizerAgent ──► OpenAI/Together/Gemini/OpenRouter via custom `llm.py`
  │
  ▼
Redis (Upstash) ── keys `state:{id}` (TTL 24h) + `report:{id}` (TTL 7d)
  │
  ▼
SSE/WebSocket stream back to client
```

**Important**: There is **no SQL database** and no separate worker/queue system (e.g., Celery/ARQ/RQ). State and reports are persisted to **Upstash Redis** (async `redis` client), so data survives process restarts but not a multi-worker deployment of in-memory `streams`. `DB_TYPE`/`DB_PATH`/`REDIS_URL` in `.env` are dead vars; `UPSTASH_REDIS_URL` is the live one. No authentication service exists.

### 4.2 Step-by-step request lifecycle (streaming path)

1. `POST /run` receives `query` as query parameter (not JSON body); also fires a Pushover "FinsightAI Used" notification.
2. `uuid.uuid4()` generates `state_id`.
3. `streams[state_id] = asyncio.Queue()` creates a queue for progress events.
4. `asyncio.create_task(run_agent_job(state_id, query))` starts the pipeline without blocking the response.
5. Client receives `{ "job_id": state_id }`.
6. Client connects to `GET /ws/{state_id}`.
7. WebSocket endpoint listens on `streams[state_id]`, reads each queued event (`status`, `progress`, `done`, etc.), and pushes it to the connected client in real     time; it stays open until the job ends or the client disconnects, then closes the stream.
8. Inside `run_agent_job`:
   - Creates `AgentState(task=query, state="initialized")` and sets `conversation_context` to a plain dict: `{meta: {generated_at, scope: "US equities", data_freshness_days: 180}, companies, financial_metrics, news_events, analyst_judgements}`.
   - `save_state` persists it to Redis Upstash.
   - `route(query, state_id, state)` calls OpenAI Agents `Runner.run` (max 3 turns, model `gpt-4o-mini`) to get `RouteAgentResponse`.
   - For each company in `resp.companies`, resolves ticker via `resolve_ticker` (httpx → Yahoo Finance; fallback `company.upper()`), deduped through a `mapping` dict.
   - Sets `state.companies`, `state.ticker`, `state.conversation_context["companies"]`; saves state.
   - Spawns `QuantAgent` and `NewsAgent` concurrently with `asyncio.gather(..., return_exceptions=True)`.
   - `QuantAgent.run(state_id, state)` loops over `state.ticker`, calls `analyze_company` (async wrapper over sync `yfinance` via `asyncio.to_thread`), then asks the LLM for a 120–200 word "Financial Highlights" summary.
   - `NewsAgent.run(state_id, state)` concurrently fetches filtered/classified/ranked events for every ticker, then asks the LLM for "AI News Insights".
   - `Synthesizer.run(state_id, state)` builds a system prompt embedding `SCHEMA_HINT`, calls `generate_structured_report(system, payload, retries=2)`.
   - `generate_structured_report` calls `chat(...)` **without** `response_format` (plain chat completion), parses JSON, hydrates into `ReportSchema` dataclasses, and retries up to 2 times appending the error to the system prompt.
   - `_normalize_report` clamps scores to 0–100, trims rationale to ≤3 items, sorts scores descending, and derives missing outlooks from scores.
   - Runner sets `state.state = "Finalizing"`, saves state + report to Redis upstash, puts `completed` status and `done` events, and fires a success Pushover notification.
   - `finally`: sleeps 1s, removes the stream queue, `delete_state` (Redis).
9. SSE generator sees `type: done`, breaks, and closes the stream.

### 4.3 Non-streaming lifecycle (testing)

`app/main.py` uses `run_agent_job_nostream(state_id, query)`:
- Same pipeline, but no queue, no progress messages, no Pushover, and `asyncio.gather(*agent_jobs)` **without** `return_exceptions=True` (one failing agent aborts the job).
- Ends with `save_state`, `delete_report`, `delete_state` (cleanup happens).

---

## 5. Authentication & Authorization

### 5.1 Actual implementation
**There is no authentication or authorization in this codebase.**

- No login/logout endpoints.
- No JWT, session cookies, API keys, or OAuth flow.
- No permission decorators on routes.
- CORS is configured with an **explicit allowlist**: `["http://localhost:3000", "http://localhost:8000", "http://localhost:8080", "https://www.finsight-ai.xyz"]`, with `allow_credentials=True`.
- All endpoints are fully public.

### 5.2 Token/cookie handling
- Not applicable.

### 5.3 Security measures currently present
- **None related to identity/access control**.
- Job IDs are UUIDs, which are unguessable (best-effort obscurity for `/report/{id}`, `/state/{id}`).
- CORS restricted to local dev origins + the deployed finsight-ai.xyz domain.
- State/report keys in Redis expire after 24h / 7 days (natural data retention).

### 5.4 Common interview questions & how to answer
- *“How do you authenticate users?”* → Currently the system is single-user / demo; there is no auth. Production should add OAuth2/JWT or API-key auth (CORS is already restricted to known origins).
- *“How do you prevent one user from reading another user’s report?”* → At present, anyone with the UUID can `GET /report/{id}` or `/state/{id}`. A real system needs user-scoped authorization and signed/encrypted URLs.
- *“Where are secrets stored?”* → In a committed `.env` file visible in the repo. This is a serious security flaw and must be rotated/ignored immediately.

---

## 6. Database

### 6.1 Persistent storage used in practice
Persistence is backed by **Upstash Redis** (serverless Redis) via `app/persistence/redis_store.py`.

- `RedisStateStore` — key `state:{state_id}`, JSON payload (dataclass-serialized), **TTL 86400s (24h)**. `get()` re-hydrates into `AgentState(**state_dict)`.
- `RedisReportStore` — key `report:{state_id}`, **TTL 604800s (7 days)**. `get()` returns a raw dict.
- Connection: `app/utils/redis_upstash.py` — `pydantic-settings` `Settings` reading `UPSTASH_REDIS_URL` from `.env`, with an `lru_cache`d async `redis.asyncio.Redis` client (`decode_responses=True`).

`.env` also declares dead vars `DB_TYPE=sqlite`, `DB_PATH=./data/agent_state.db`, `REDIS_URL=redis://localhost:6379/0` — never read by application code.

### 6.2 Schema / models

**`AgentState`** (`app/schemas/schema_state.py`) — dataclass:(when you want to use class as a container)
```python
@dataclass
class AgentState:
    state: str
    task: str
    companies: List[str]
    ticker: List[str]
    financial_metrics: Dict[str, Any]
    news_events: List[Dict[str, Any]]
    ai_news_insights: List[Dict[str, Any]]
    conversation_context: ConversationContext        # typed as dataclass, used as dict at runtime
    conversation_history: List[Dict[str, str]]       # never actually appended to
```

**`ConversationContext`** (`app/schemas/schema_conversation_context.py`) — dataclass with `companies`, `ai_financial_highlights`, `ai_news_insights`. **Code smell**: the runners/agents assign a plain dict to this field (`{meta, companies, financial_metrics, news_events, analyst_judgements}`) and index it like `ctx["financial_metrics"][ticker]`, so the declared type and runtime shape disagree (this is how `state.analyst_judgements` ends up in the persisted JSON).

**`ReportSchema`** (`app/schemas/schema_report.py`) — nested dataclasses:
- `summary: str`
- `financial_comparison: List[FinancialComparison]`, where `FinancialComparison` nests `Growth {revenue_qoq, revenue_yoy}`, `Profitability {gross_margin, operating_margin, net_margin}`, `CashFlow {fcf_margin, trend}`, `BalanceSheet {net_debt_equity, interest_coverage}`, `Valuation {forward_pe, ev_ebitda}`, plus `highlights: List[str]`
- `news_impact: List[NewsImpact]` (`event_type, importance, date, headline, summary, source`)
- `scores: List[CompanyScore]` where `CompanyScore` has `score: int` and `rationale: List[RationaleItem {text, supports}]`
- `outlooks: List[CompanyOutlook]` (`outlook: Literal["Bullish","Neutral","Bearish"]`)
- `confidence: Literal["High", "Medium", "Low"]`

### 6.3 Relationships
- One `state_id` maps to one `AgentState` (key `state:{id}`) and one report (key `report:{id}`) in Redis.
- `companies` and `ticker` are parallel lists (index-aligned). The router dedupes tickers via a local `mapping` dict but assigns `state.companies = resp.companies` verbatim, so ordering/dedup drift between the two lists is a real hazard.

### 6.4 Indexes / expiry
- None needed. Redis key lookup is O(1). TTLs provide automatic expiry (24h state, 7d reports).

### 6.5 Query optimization
- `QuantAgent` runs `yfinance` work in `asyncio.to_thread` so the event loop is not blocked.
- `NewsAgent` fetches each ticker concurrently with `asyncio.gather`.
- Redis reads/writes are native async calls on a single shared client (no extra threads).
- News filtering/ranking reduces token volume sent to the LLM.

### 6.6 Potential improvements
- The `conversation_context` field type (`ConversationContext` dataclass) should match its runtime dict shape, or the agents should use attribute access.
- Add `created_at`, `updated_at`, and `user_id` to persisted state/report keys.
- Normalize company↔ticker mapping from parallel lists to a `Dict[str, str]`.
- Index metadata in a queryable store (PostgreSQL) for report search; keep Redis as cache/queue.
- Add a real job queue (Redis Streams / ARQ / Celery) instead of in-memory `asyncio.Queue` so jobs survive restarts and scale horizontally.

---

## 7. API Design

### 7.1 Endpoint inventory

| Method | Path | Purpose | Notes |
|---|---|---|---|
| `POST` | `/run?query=...` | Start a new analysis job | Returns `{job_id}`; launches background task; Pushover notify |
| `GET` | `/report/{state_id}` | Retrieve final clean report | Reads `report:{state_id}` from Redis |
| `GET` | `/state/{job_id}` | Retrieve persisted full state | Reads `state:{job_id}` from Redis via `get_state` |
| `GET` | `/chat/{job_id}?query=...` | Follow-up Q&A | Runs `ConversationAgent` over persisted state |
| `GET` | `/stream/{job_id}` | SSE progress stream | Returns `text/event-stream` with `X-Accel-Buffering: no` |
| `WebSocket` | `/ws/{job_id}` | Bidirectional progress stream | Accepts connection, streams same events |

### 7.2 Request/response flow per endpoint

**`POST /run`**
- Input: query string via query parameter.
- Validation: None (empty string accepted).
- Side effects: creates UUID, creates queue, starts background task, fires `notify("FinsightAI Used", ...)`.
- Response: `{"job_id": "<uuid>"}`.

**`GET /report/{state_id}`**
- Input: path parameter.
- Reads Redis key `report:{state_id}`. Returns the JSON payload or `None` (not an HTTP error).
- No standardized error schema.

**`GET /state/{job_id}`**
- Returns the full serialized `AgentState` from Redis key `state:{job_id}` (re-hydrated via `AgentState(**dict)`).
- Returns `None` if missing.

**`GET /chat/{job_id}?query=...`**
- Loads persisted state from Redis, calls `chat(system=..., user=query, conversation_history=state.conversation_history)`.
- `conversation_history` is a list but is never appended to, so there is effectively no memory across turns.
- Returns the LLM answer string directly.

**`GET /stream/{job_id}`**
- Returns an SSE stream. Each event is `data: <json>\n\n`.
- Message types actually emitted: `status` (with `stage` in `initialized | routing | quant | news | processing | generating | completed`), `error`, `done`. (No `agent_start`, `processing`, or `result` message types exist in code.)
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
- API returns `None` (for missing `/report`/`/state`) or `{"error": "..."}` strings rather than HTTP status codes (`404`, `500`).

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
- Each company is mapped to a Yahoo Finance symbol via `resolve_ticker` (httpx GET to `query2.finance.yahoo.com/v1/finance/search`, timeout 10s); on any error it falls back to `company.upper()` (never raises). Tickers are deduped through a local `mapping` dict.
- Sets `state.companies`, `state.ticker`, `state.conversation_context["companies"]` and saves state to Redis.

**Files:** `app/agent_router/intent_router.py`.

**Why this approach:** Using OpenAI Agents SDK handles prompt parsing and structured output automatically.

**Weakness:** The instruction hard-codes `Always have both the agents.`, so even a pure news query will trigger the quant agent.

### 8.3 Quantitative analysis

**How it works:**
- `QuantAgent.run` iterates over `state.ticker`.
- `quant_function.analyze_company` calls `yfinance` synchronously but is wrapped with `asyncio.to_thread`.
- Computes **13 deterministic metrics** (`analyze_company_sync`):
  - Gross margin quarterly + z-score/flag (`abs(z) > 2`)
  - Revenue growth QoQ/YoY + z-score
  - Operating margin + z-score
  - Profitability ratios ROE/ROA from `ticker.info`
  - FCF margin from cash flow / income alignment (`align(join="inner")`)
  - Net margin, R&D intensity, SG&A ratio
  - Current ratio, quick ratio, net debt/equity, interest coverage (balance sheet)
  - Valuation multiples (trailing/forward P/E, P/S, EV/Sales, EV/EBITDA)
- Returns `{ summary: {metrics_analyzed, alerts, flagged_metrics}, details }` or `{"error": ...}`.
- **Then** `QuantAgent` calls the LLM (`system_prompt`/`user_prompt`) to produce a 120–200-word "Financial Highlights" section and stores it in `ctx["ai_financial_highlights"]`.
- Sets `state.financial_metrics = metrics` and saves state.

**Files:** `app/agents/quant_agent.py`, `app/utils/quant_data/quant_function.py`.

**Why this approach:** Code computes deterministic metrics, so numbers are factual; the LLM only interprets them, reducing hallucination.

**Possible interview questions:**
- How do you handle missing data? → `_safe_df`, `_safe_series`, `_metric_error` return structured error objects; `_get_row` tries candidate row names.
- Why `asyncio.to_thread`? → `yfinance` is CPU/IO-blocking; offloading keeps the event loop responsive.

### 8.4 News filtering

**How it works:**
- `NewsAgent` fetches all tickers concurrently (`asyncio.gather` + `return_exceptions=True`, failures dropped).
- `finnub_news_filter.py` fetches 180 days of news from Finnhub (`MAX_DAYS=180`), caps the raw feed at `MAX_FETCH=300`, and runs a **scored ranking pipeline**:
  1. `filter_by_source` (trusted-source allowlist: Reuters, Bloomberg, Wall Street Journal, CNBC, Financial Times, Apple Investor Relations, BusinessWire/Business Wire, Yahoo, Yahoo Finance)
  2. `filter_by_ticker_relevance` (symbol / `related` field / text mention)
  3. `filter_by_time` (180-day window)
  4. `filter_by_keywords` (`IMPORTANT_KEYWORDS` list)
  5. `deduplicate` (by headline)
  6. `classify_event` → taxonomy: `earnings, guidance, m&a, capital allocation, product, ai, leadership, lawsuit, regulation, macro, supply chain, partnership, investment, cybersecurity` (drop `other`), storing `_etype`
  7. `rank_news` → `_score_item` (recency + `SOURCE_SCORES` + keyword hits + ticker mention + category boosts: earnings +80, m&a +70, leadership +70, regulation +70, lawsuit +60, product +50, ai +50, …)
  8. Top `TOP_EVENTS=15`, mapped to `{date, headline, summary}`.
- **Then** `NewsAgent` calls the LLM for "AI News Insights" and stores it in `state.ai_news_insights`; `state.news_events` holds `[{company, news: [events]}]`.

**Files:** `app/agents/news_agent.py`, `app/utils/news_filter/finnub_news_filter.py`.

**Why this approach:** Reduces noisy news to financially relevant, trustworthy, ranked events before synthesis.

**Weakness:** `filter_by_source` runs **first**, so any keyword-relevant article from a non-trusted source never reaches the pipeline. For many small-cap stocks, trusted-source coverage is sparse (recall loss).

### 8.5 Structured report synthesis

**How it works:**
- `Synthesizer` builds a system prompt embedding `SCHEMA_HINT` (JSON shape for `ReportSchema`) + strict rules (no invented numbers, scores 0–100 sorted descending, ≤3 rationale items, `supports` as JSON-path references).
- Calls `generate_structured_report(system, payload, retries=2)` where payload = `{financials, events}`.
- `report_structured_ouptut.py` calls `chat(system, payload)` **without** `response_format` (no `chat.completions.parse`; all providers do plain `chat.completions.create` with `tools=[]`), then `json.loads`, then `_hydrate_report_schema` defensively coerces raw dicts into the nested `ReportSchema` dataclasses.
- Retries on `json.JSONDecodeError / TypeError / ValueError`, appending the error to the system prompt; raises `RuntimeError` after retries.
- `Synthesizer.run` then calls `_normalize_report`: clamps scores to 0–100, trims rationale to ≤3 items (text ≤280 chars, ≤3 supports), sorts scores descending, derives missing outlooks from scores (≥70 Bullish, ≥40 Neutral, else Bearish), filters invalid outlooks. Saves report to Redis and stores per-company `analyst_judgements` in context.

**Files:** `app/agents/synthesizer_agent.py`, `app/utils/report_structured_ouptut.py`.

**Why this approach:** Structured output + defensive hydration + deterministic normalization keeps the report machine-readable and UI-safe even when the LLM deviates.

**Weakness:** No provider receives a true schema-constrained `response_format` anymore; correctness depends on prompt adherence plus post-hoc clamping/hydration. Default synthesis model is `gpt-5` (via `MODEL_MAP`), not `gpt-4o-mini`.

### 8.6 Follow-up conversation

**How it works:**
- `ConversationAgent` loads persisted state from Redis.
- Calls `chat(system=SYSTEM.format(conversation_context=...), user=question, conversation_history=state.conversation_history)`.
- The old bounded rolling `conversation_memory` string with a 1200-char cap is **commented out** (`_update_memory`); it was replaced by a `conversation_history: List[Dict[str, str]]` field that is never appended to.
- Saves state back (unchanged) and returns `resp.choices[0].message.content.strip()`.

**Files:** `app/agents/conversation_agent.py`.

**Why this approach:** Keeps context small and cost-controlled.

**Weakness:** There is effectively no working memory across turns (history is never updated), `chat()`'s `conversation_history` param is typed `Optional[str]` but receives a list, and history is appended after the user message. No semantic memory or vector retrieval.

---

## 9. Design Decisions

### 9.1 Multi-provider LLM abstraction
- **Decision:** A custom `llm.py` with `set_provider`, `get_provider`, `MODEL_MAP`, and per-provider client factories (OpenAI, Together, OpenRouter, Gemini via OpenAI-compatible `base_url`).
- **Why:** Allows switching providers without changing agent code.
- **Trade-off:** The abstraction **does not** deliver provider-agnostic structured output — no provider path currently passes `response_format` (the `structured_output` param exists but is unused by `generate_structured_report`). All providers do plain chat completion; the JSON contract is enforced post-hoc by `_hydrate_report_schema` + `_normalize_report`.
- **Alternative:** Pass `response_format`/JSON-mode uniformly for all providers (each OpenAI-compatible provider exposes it), or use `instructor`/outlines for schema-enforced generation.

### 9.2 Redis-backed persistence
- **Decision:** Persist full `AgentState` and the final report to Upstash Redis (`state:{id}` TTL 24h, `report:{id}` TTL 7d) via `app/persistence/`.
- **Why:** Durable across process restarts, simple, serverless (Upstash), no local DB to manage.
- **Trade-off:** No relational querying, no per-user scoping, TTLs mean data vanishes after 24h/7d, and the in-memory `streams` queues still don't survive restarts.
- **Alternative:** PostgreSQL for reports/users + Redis as cache/queue + a message broker for streaming.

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
2. **LLM calls are sequential** for routing and synthesis; there is no batching. Plus two extra per-job LLM calls (financial highlights, news insights).
3. **Redis round-trips per stage** — state is written several times per job (router, quant, news, synthesizer, finalize); each is a network hop to Upstash.
4. **`notify()` uses blocking `requests`** synchronously inside `POST /run` and the runner (blocks the event loop for up to 10s on failure).
5. **No caching** for repeated tickers or repeated news fetches across jobs.

### 10.2 Optimizations already present
- `NewsAgent` fetches tickers concurrently.
- `yfinance` work runs in a thread pool.
- Redis reads/writes are native async calls on a shared client.
- `asyncio.gather(..., return_exceptions=True)` in streaming runner prevents one failed agent from tearing down another.
- News filtering/ranking reduces token volume sent to the LLM.

### 10.3 Possible future optimizations
- Add async HTTP cache (`aiocache` or HTTP-level `Cache-Control`) for Finnhub/Yahoo calls.
- Prefetch/populate a ticker → company cache and company → ticker cache.
- Use a real task queue (Celery/ARQ/RQ) with retries and concurrency limits.
- Batch LLM synthesis across similar jobs or use cheaper models for routing.
- Move `notify()` off the hot path (background task / async HTTP) and use structured logging instead of `print`.

---

## 11. Security

### 11.1 Existing security measures
- CORS restricted to local dev origins + `https://www.finsight-ai.xyz` (with `allow_credentials=True`).
- Job IDs are UUIDs, which are hard to guess.
- State/report Redis keys auto-expire (24h / 7d TTLs) — bounded exposure window.
- `filter_by_time` rejects stale news; `filter_by_source` reduces untrusted input; `rank_news` downgrades low-trust sources.
- `Synthesizer` prompt explicitly instructs the model not to hallucinate numbers and to use only provided data; `_normalize_report` clamps/validates output in code.
- Fly.io `force_https = true` for the deployed service.

### 11.2 Weaknesses (critical)
1. **`.env` file with real API keys is tracked in git.**  
   `.env` contains `OPENAI_API_KEY`, `GEMINI_API_KEY`, `OPENROUTER_API_KEY`, `TOGETHER_API_KEY`, `FINNHUB_API_KEY`, `UPSTASH_REDIS_URL`, `PUSHOVER_USER`, `PUSHOVER_TOKEN`.  
   This is the single biggest risk. Keys must be rotated immediately and `.env` removed from git history (BFG/git-filter-repo). Note `.gitignore` lists `.env` but the file is already committed, so ignoring it has no retroactive effect.
2. **No authentication or authorization** — anyone can consume expensive LLM calls and external API quota.
3. **No input validation/escaping** — query is sent directly to LLM; prompt injection is possible.
4. **No rate limiting** — attackers can start unlimited jobs.
5. **Pushover secrets + user keys in git** — the notification channel can be abused/expense-spammed.
6. **Blocking `requests` call in async path** — a slow Pushover response stalls the event loop.
7. **No logging / audit trail** of who ran what query.
8. **No HTTPS enforcement in local dev**; production TLS is via Fly.io only.
9. **Agents `print` raw metrics/news/LLM output to stdout** — sensitive data in logs.
10. **LLM outputs are trusted** and returned without content policy checks.

### 11.3 Improvements
- Rotate all keys; move secrets to environment or a secret manager; purge `.env` from git history.
- Add API-key or OAuth2 authentication with FastAPI dependencies.
- Add rate limiting (`slowapi` or middleware).
- Restrict CORS further and require auth before serving `/report`/`/state`.
- Add input length limits and output content filtering.
- Replace `print` + blocking `requests` with structured async logging.
- Scope Redis keys per user and add ownership checks.

---

## 12. Deployment

### 12.1 What is actually present
- Python project with `pyproject.toml` and `uv.lock`; `uv` for dependency resolution.
- **`Dockerfile`** — multi-stage `python:3.12-slim` build, installs `uv`, `uv sync --frozen --no-dev`, copies `app/`, runs `uvicorn app.api.api:app --host 0.0.0.0 --port 8080`.
- **`fly.toml`** — Fly.io deployment (`app = finsightai-backend`, region `sin`, `force_https = true`, `auto_stop_machines = stop`, 512MB / 1 vCPU). The service is live at `www.finsight-ai.xyz`.
- **`.dockerignore`** and **`.env`** (runtime secrets injected via Fly env, but also present in the repo).
- Upstash Redis as the persistence tier.

### 12.2 What is missing
- **docker-compose.yml** (not needed for the single-machine Fly.io deploy)
- **Nginx / reverse proxy config** (Fly.io terminates TLS itself)
- **CI/CD pipeline** (GitHub Actions, GitLab CI, etc.)
- **Production ASGI server config** beyond a single `uvicorn` process (`gunicorn` appears in `requirements.txt` as an unused stray)
- **Central settings management** (only `redis_upstash.py` has a `pydantic-settings` `Settings`; no `app/config.py`)
- **Health check / liveness / readiness endpoints**
- **Redis provisioning scripts** (Upstash is provisioned manually via env var)

### 12.3 How you would harden/scale deployment today
1. Move secrets to a secret manager (Fly secrets / env injection) and purge `.env` from git history.
2. Use multi-worker `gunicorn`/`uvicorn` **or** scale machines on Fly.io — but remember in-memory `streams` queues are per-process, so SSE/WS need a shared pub/sub (Redis Streams) before horizontal scaling.
3. Move job execution to a real queue (Redis + ARQ/rq/celery) so jobs survive deploys/restarts.
4. Add health-check endpoints and structured logging.
5. Keep single-machine mode for now: it works because `state`/`report` are in Redis and only the stream queues are in-memory.

---

## 13. Code Quality

### 13.1 Good practices followed
- Async FastAPI endpoints and async runner.
- Deterministic financial metrics separated from LLM reasoning.
- Structured output with retries + defensive hydration + post-hoc normalization.
- Concurrent news fetching per ticker.
- Errors wrapped in structured objects (`_metric_error`) rather than crashing.
- Type hints on dataclass fields and many function signatures.
- `asyncio.to_thread` to avoid blocking the event loop for `yfinance`.
- Centralized LLM client factory (`app/utils/llm.py`).
- Async Redis persistence with TTLs instead of the earlier JSON-file approach.

### 13.2 Code smells
1. **README is aspirational and out of sync** with actual code (mentions config.py, MCP, UI, critic, logger, tests — all missing).
2. **Dead imports/files:** `test/test.py` imports `fetch_ticker_data` and `excel_export` modules that do not exist in `app/`; `FINNHUB_API_KEY` duplicated in code and tests (`test3.py`, `test4.py` hardcode it).
3. **`run_agent_job` vs `run_agent_job_nostream` duplication** — shared orchestration logic should be refactored into one function with a `stream: Queue | None` parameter.
4. **Global mutable state** (`streams`) makes testing and horizontal scaling hard.
5. **`if state_id not in streams: streams[state_id] = asyncio.Queue()` in `/run` and `/stream`** can create orphan queues; `/stream` hangs forever on unknown IDs.
6. **Silent exception swallowing** in streaming agent gather; partial failures are invisible to the client except possibly missing data.
7. **Hard-coded constants** scattered: `MAX_DAYS=180`, `MAX_FETCH=300`, `TOP_EVENTS=15`, `max_wait=5`, `data_freshness_days=180`, retries, model names.
8. **Inconsistent error schema** (`None`/`{"error": "..."}` strings instead of HTTP exceptions).
9. **Dead/commented code** in `conversation_agent.py` (`_update_memory` rolling memory, `payload` block) and dead `conversation_history` — memory feature is effectively disabled.
10. **`app/main.py` hard-codes the query** `"Evaluate Walmart financial performance and outlook."`; not a useful CLI in production.
11. **`set_provider` global flag** is not thread-safe; concurrent requests could race.
12. **`conversation_context` type mismatch** — declared as `ConversationContext` dataclass but assigned/accessed as a dict (`ctx["financial_metrics"][ticker]`, `ctx["analyst_judgements"]`) in runner/agents; `RedisStateStore.get` re-hydrates it as a raw dict via `AgentState(**state_dict)`.
13. **Blocking `requests` (Pushover) called synchronously inside async endpoints** — blocks the event loop.
14. **`chat()` type/layout bug** — `conversation_history` typed `Optional[str]` but receives a list, and is extended *after* the user message (wrong ordering for OpenAI API).
15. **Synthesizer saves report + state but the runner ignores the saved `save_report` in the nostream path** (nostream calls `save_state`, then `delete_report`/`delete_state` — the report is effectively discarded).

### 13.3 Refactoring suggestions
- Centralize env config into a single Pydantic Settings module (extend `app/utils/redis_upstash.py` pattern).
- Extract a single `run_pipeline(state_id, query, queue=None)` function.
- Replace globals with injected state manager and stream publisher interfaces.
- Add Pydantic request/response models and consistent HTTP errors.
- Add unit tests with mocked `yfinance`, Finnhub, Redis, and LLM responses.
- Use Python `logging` instead of `print`.
- Make `notify()` non-blocking (background task / async HTTP).
- Reconcile `ConversationContext` dataclass with runtime dict usage (pick one).

---

## 14. Resume Explanation

### 14.1 Two-minute pitch

> “I built a financial analysis AI agent in Python and FastAPI. You send a natural-language query like ‘Evaluate Apple vs Microsoft,’ and the system resolves the companies to tickers, fetches Yahoo Finance fundamentals and recent Finnhub news, computes 13 standardized financial metrics in code, and then uses an LLM to synthesize a structured JSON report with per-company scores, rationales, outlooks, and confidence. The whole pipeline is streamed live to the client via Server-Sent Events or WebSocket, and there is a follow-up Q&A agent for digging into the persisted report.”

### 14.2 Five-minute pitch

> “This project is an end-to-end financial analysis backend built with FastAPI and an async agent architecture. The user submits a query through a REST endpoint or a small HTML demo. The backend creates a UUID job, initializes a state object, and uses the OpenAI Agents SDK to route the query to two specialized sub-agents — a quant agent and a news agent — while resolving company names to Yahoo tickers.
>
> The quant agent pulls quarterly income statements and cash flows from Yahoo Finance and computes deterministic metrics such as gross margin, revenue growth, operating margin, ROE/ROA, and free-cash-flow margin, including z-scores to flag anomalies. The news agent concurrently fetches 180 days of Finnhub news, filters by category and trusted sources, and classifies events like earnings, M&A, guidance, and regulatory filings.
>
> Both agents write their results into a shared state, and a synthesizer agent prompts an LLM with the raw JSON data plus a strict output schema to produce a final structured report. This separation of concerns — code computes numbers, LLM interprets them — is deliberate to reduce hallucination.
>
> Progress is pushed to the client over SSE or WebSocket, and the final report plus full state are persisted to Redis (Upstash) with TTLs. A conversation agent then lets users ask follow-up questions grounded in the saved context.
>
> I used `uv` for dependency management, `aiohttp` for the news client, and wrote a small multi-provider LLM wrapper supporting OpenAI, Together, Gemini, and OpenRouter. The app is already containerized (Dockerfile) and deployed on Fly.io. The next production steps would be authentication, a real job queue, and moving the stream queues to Redis pub/sub so it scales horizontally.”

### Business- orientend Pitch
This project is an AI-powered financial analysis platform that helps users analyze a public company by combining quantitative financial metrics with recent news into a single structured report. Instead of manually reading financial statements and dozens of news articles, a user simply enters a company name, and the system automatically gathers the data, analyzes it, and generates an AI-assisted investment summary. The goal was to combine deterministic financial calculations with LLM reasoning while minimizing hallucinations.

I built the backend using FastAPI with an asynchronous multi-agent architecture based on the OpenAI Agents SDK. Users submit a company name through either a REST API or a small HTML demo. The backend creates a unique job ID, initializes a shared state object, resolves the company name to its Yahoo Finance ticker, and orchestrates multiple specialized agents to process the request concurrently.

The system consists of two primary analysis agents. The quantitative agent retrieves quarterly financial statements and cash flow data from Yahoo Finance and computes financial metrics such as revenue growth, gross margin, operating margin, ROE, ROA, and free cash flow margin. It also calculates z-scores to identify unusual trends or potential anomalies. Since these values are computed programmatically rather than generated by an LLM, the numerical analysis remains deterministic and reliable.

In parallel, the news agent fetches approximately 180 days of company news from Finnhub using asynchronous HTTP requests with aiohttp. It filters articles based on trusted publishers and relevant categories, then classifies important business events such as earnings releases, mergers and acquisitions, guidance updates, regulatory filings, and other significant developments.

Both agents write their outputs into a shared state object. A synthesizer agent then takes the structured financial metrics and categorized news, along with a strict output schema, and prompts an LLM to generate a final investment report. This architecture intentionally separates responsibilities—traditional code performs all numerical computation and data processing, while the LLM focuses only on interpretation and summarization. This significantly reduces the likelihood of hallucinated financial values.

Throughout the analysis, progress updates are streamed back to the client using Server-Sent Events (SSE) or WebSockets, allowing users to see each stage of the pipeline in real time. Once processing completes, both the generated report and the complete workflow state are stored in Redis (Upstash) with TTL-based expiry. I also implemented a conversation agent that enables users to ask follow-up questions about the analysis. Instead of reprocessing the entire pipeline, it uses the previously saved context to provide answers while keeping token usage efficient.

To keep the project modular, I used uv for dependency management and built a lightweight abstraction layer that supports multiple LLM providers, including OpenAI, Together AI, Gemini, and OpenRouter, making it easy to switch models without changing the application logic.

For production readiness, I would add PostgreSQL for structured user/report data alongside the existing Redis tier, add authentication and authorization, push job execution into dedicated background workers or a distributed queue, and move the streaming queues to Redis pub/sub so the system can scale horizontally under higher workloads. The service is already containerized and deployed on Fly.io.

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
11. What is the purpose of `conversation_history` on `AgentState`, and what is its current runtime state?
12. Where are reports and job state stored (and with what TTLs)?
13. What file defines `AgentState`?
14. What file defines `ReportSchema`?
15. How does `QuantAgent` avoid blocking the event loop?
16. How does `NewsAgent` fetch multiple tickers?
17. What streaming protocols are supported?
18. What is the role of `app/stream.py`?
19. What does `generate_structured_report` do on failure?
20. How many retries does the report attempt before raising `RuntimeError`?
21. What is the purpose of `intent_router.resolve_ticker`?
22. What news categories are in `ALLOWED_CATEGORIES` — and is `filter_by_category` actually invoked in the pipeline today?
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
5. Explain the difference between `AgentState` and the persisted `state:{id}` JSON in Redis.
6. What happens if `GET /stream/{job_id}` is called for a job that never existed?
7. How does the system handle a missing ticker symbol from Yahoo?
8. CORS is restricted to known origins — what residual risks remain (credentials, no auth)?
9. The news pipeline applies `filter_by_source` **first**. Why is that order risky for small-caps?
10. How could a malicious user abuse `POST /run`?
11. What data structure maps `companies` to `tickers`? What is its fragility?
12. Why does the streaming runner use `return_exceptions=True` while the non-streaming runner does not?
13. How does `ConversationAgent` currently handle memory (and what is broken about it)?
14. Why does no LLM provider receive `response_format` for structured output today, and how is the JSON contract enforced instead?
17. What scenario would cause the WebSocket endpoint to send `"Job not found or timed out"`?
18. How would you add a third sub-agent (e.g., a macro-economics agent) to the pipeline?
19. What is the advantage of computing metrics in Python instead of asking the LLM to compute them?
20. `.env` is listed in `.gitignore` yet still a security concern — why?
21. What would happen if two requests called `set_provider("openai")` and `set_provider("together")` concurrently?
22. How does `quant_function.analyze_fcf_margin` align FCF and revenue series?
23. Why does the synthesizer append the prior error to the system prompt on retry?
24. What is the significance of `X-Accel-Buffering: no` in the SSE headers?
25. How would you rate-limit job creation?
26. Why might `companies` and `ticker` get out of sync?
27. What is the purpose of the `SCHEMA_HINT` dictionary in `synthesizer_agent.py`?
28. How would you test `QuantAgent` without making real Yahoo Finance calls?
29. Both runners now call `delete_state` — what cleanup asymmetry remains (streams queue, nostream path)?
30. Which `.env` vars are actually read by code today, and which are dead (SQLite/Redis/LOG)?

### 15.3 Hard (30)

1. Design a production deployment for this application with horizontal scaling; how would you keep the streaming contract intact?
2. How would you prevent prompt injection in the user query that reaches the router and synthesizer?
3. The system currently produces one report per job. How would you support recurring scheduled reports with historical diffing?
4. Propose a schema for PostgreSQL that replaces the Redis JSON blobs while preserving the same report/state queries.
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
19. The project already persists state/report to Redis (Upstash). How would you evolve this into a per-user, multi-worker design while keeping the runner testable?
20. Yahoo Finance data can be inaccurate. How would you add confidence levels or alternative data-source fallbacks per metric?
21. What data retention policy applies to the `state:{id}` / `report:{id}` Redis keys today (TTLs)? How would you add archival/cleanup for compliance?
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
- “Your stream queues are in memory (though state/report live in Redis). Sketch the first change you would make to run this on Kubernetes with 3 replicas.”
- “`yfinance` is synchronous and runs in `asyncio.to_thread`. How many concurrent jobs can you run before thread exhaustion becomes a problem?”
- “You have no backpressure. How would you limit the number of in-progress jobs?”

### Security
- “I see `.env` is in your repo with real API keys. Walk me through the exact remediation steps, including git history.”
- “There is no auth. If you had to add it in one hour, what would you do and what would you defer?”
- “CORS is restricted to a fixed origin list but there is still no auth. What can a malicious website still do?”

### Database
- “`.env` declares `DB_TYPE=sqlite`, `DB_PATH`, and `REDIS_URL`, but the code actually uses `UPSTASH_REDIS_URL`. Why the mismatch, and what consolidation plan would you propose?”
- “Company names and tickers are stored in two parallel lists. What bugs can that cause, and how would you model it in SQL?”

### LLM / Agents
- “What happens if the LLM returns valid JSON but with a score outside 0–100? Where is that enforced?” (Answer: `_normalize_report._clamp` in `synthesizer_agent.py`.)
- “No provider currently gets `response_format` — structured output relies on prompt adherence + `_hydrate_report_schema` + `_normalize_report`. What would a provider-agnostic schema-enforced solution look like?”
- “The synthesizer prompt tells the model not to hallucinate. Is that sufficient? Why or why not?”

### Design decisions
- “Why did you choose SSE and WebSocket instead of long polling or GraphQL subscriptions?”
- “Why persist the full `AgentState` alongside the clean `ReportSchema` in Redis? What consistency guarantees exist between them?”

---

## 17. Improvements That Would Impress Interviewers

1. **Extend Redis persistence with Postgres** — durable, queryable, multi-user (Redis already stores state/reports).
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
15. **Finish containerization story** — Docker exists; add docker-compose + CI/CD via GitHub Actions.
16. **Extend the Settings layer** — consolidate `os.getenv` calls into one `pydantic-settings` module (a small version already exists in `redis_upstash.py`).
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

### 18.3 In-memory stream queues (state is in Redis)
- **Criticism:** “Stream queues and job orchestration die on restart; multi-worker will break SSE/WS.”
- **Defense:** “State and reports are already durable in Redis; only the live progress streams are in-process. That is fine for a single-machine Fly.io deploy.”
- **Improve:** Move progress events to Redis Streams / pub-sub and the job execution to a durable queue.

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

### 18.8 CORS / unauthenticated endpoints
- **Criticism:** “Any website can call your backend from the browser; endpoints are still open.”
- **Defense:** “CORS is restricted to local dev origins plus finsight-ai.xyz; the real gap is that there is no auth at all.”
- **Improve:** Move `allow_origins` to environment config and add API-key/OAuth auth in front of `/run`, `/report`, `/state`.

### 18.9 Silent exception swallowing in streaming gather
- **Criticism:** “If the quant agent fails, the user just gets a partial report with no warning.”
- **Defense:** “The design prioritizes partial success; we would add aggregated per-agent status and explicit failure messages.”
- **Improve:** Store per-agent `error` fields in `AgentState` and surface them in the `status`/`error` stream events.

### 18.10 Hard-coded constants everywhere
- **Criticism:** “Configuration is scattered.”
- **Defense:** “A small `Settings` class exists for Redis (`redis_upstash.py`); the remaining constants (days, caps, models) are easy to centralize once the domain stabilizes.”
- **Improve:** Create a single `app/config.py` with `class Settings(BaseSettings)` and move constants there.

### 18.11 Follow-up chat memory is effectively broken
- **Criticism:** “The conversation agent has no working memory between turns.”
- **Defense:** “The rolling-memory implementation was removed in the latest refactor; the `conversation_history` field is wired into the prompt but never appended to. This is a known regression.”
- **Improve:** Append `{role, content}` turns to `conversation_history` after each Q&A (with a token-aware cap), or restore a bounded rolling summary.

---

## Final Notes

- **Be honest in interviews:** This is a strong proof of concept with clear productionization path. Do not oversell missing components (tests, auth, CI/CD) as implemented; note that Docker + Fly.io deployment and Redis persistence already exist.
- **Lead with strengths:** Async architecture, deterministic metrics vs LLM reasoning separation, per-agent LLM summarization, defensive hydration + normalization of LLM output, concurrent agents, multi-provider LLM abstraction, Redis-backed persistence, streaming UX, Pushover ops notifications.
- **Acknowledge gaps candidly:** No auth, no tests, no CI/CD, README aspirational, conversation memory non-functional, `.env` secrets tracked in git. For each gap, have a concrete fix and trade-off analysis ready.

Good luck with your interviews!
