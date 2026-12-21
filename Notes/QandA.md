**so /stream endpoint is used for nothing. we use asyncio.Queue() for progress events, what are possible alternative which I could have usen, what are it's tradeoffs**

First, on your point about `/stream`: correct — it's the SSE *twin* of the WebSocket endpoint, reading the same queue. If your frontend always uses WS, `/stream` is dead code. Options are to delete it, or (if you later drop WebSocket) make it the primary transport.

Now the main question — alternatives to `dict[job_id] → asyncio.Queue` for delivering progress events.

## What the current approach gets you

- Producer (background job) and consumer (WS handler) fully decoupled — job runs before the socket exists and survives disconnects
- Two transports from one feed (WS + SSE)
- Zero infra, built into asyncio

**Its weaknesses:**
- **In-memory, per-process** — breaks if you ever run `uvicorn --workers 2` or deploy more than one instance (job lands in worker A, the socket in worker B, queue lookup fails)
- **Single consumer** — two tabs/threads on the same `job_id` would race on `queue.get()` and split the messages
- **No fan-out, no replay** — once read, events are gone; a late-joining client sees only whatever is still buffered
- **Unbounded buffering** — if the client never connects, the job keeps pushing into an unbounded queue until cleanup
- **The 5s race handshake** (`api.py:57-67`) is a symptom of this design

## Alternatives

### A. Direct WebSocket push (run the job inside the WS handler)

```python
@app.websocket("/ws/run")
async def ws_run(ws: WebSocket, query: str):
    await ws.accept()
    try:
        await run_agent_job(ws, query)   # job calls ws.send_json(msg) directly
    except WebSocketDisconnect:
        cancel_task(...)
```

- **Pros:** simplest possible; no broker at all; disconnect naturally cancels the job; backpressure is handled by the socket's own send buffer
- **Cons:** client must connect *before* the job starts (your `POST /run → returns job_id → connect later` flow dies); no reconnect/replay; SSE support gone; slow client blocks the whole pipeline on `send`

### B. Socket registry + fan-out (no queue, still decoupled job)

```python
connections: dict[str, set[WebSocket]] = defaultdict(set)  # job_id → sockets

async def emit(job_id, msg):
    dead = [ws for ws in connections.get(job_id, ())
            if not await safe_send(ws, msg)]
    # remove dead sockets...
```

- **Pros:** job still runs decoupled from connection lifecycle; supports multiple concurrent clients per job
- **Cons:** no buffering — clients that connect *after* an event miss it forever (this is the real killer vs. a queue); still in-memory/per-process

### C. Redis Pub/Sub ⭐ (you already depend on Redis)

```python
# producer (in job)
await redis.publish(f"progress:{job_id}", json.dumps(msg))

# consumer (WS handler)
pubsub = redis.pubsub()
await pubsub.subscribe(f"progress:{job_id}")
async for msg in pubsub.listen():
    ...
```

- **Pros:** works across **multiple workers/instances** — this is the main thing the in-memory dict cannot do; natural fan-out to any number of subscribers; no dict/queue registry to manage; message ordering per channel is preserved
- **Cons:** **fire-and-forget** — if no subscriber is listening, events vanish (same as a queue with no consumer, but no buffering at all for the connect race); slow subscribers get no buffering (messages dropped when the socket is slow); Upstash/Redis-as-a-service adds a small hop latency vs. in-process

### D. Redis Streams (`XADD` / `XREAD`)

```python
await redis.xadd(f"stream:{job_id}", msg)          # producer
msgs = await redis.xrange(f"stream:{job_id}", min=last_id)  # consumer, resumable
```

- **Pros:** everything Pub/Sub gives you (multi-worker, fan-out) **plus retention and replay** — a client can connect late and read from the start, reconnecting clients resume from `last_id`; the stream *is* the registry, no dict needed; natural fit since you already persist `state:` and `report:` in Redis
- **Cons:** most complex to set up correctly — need a `MAXLEN` trim policy, `XREAD BLOCK` for push-like behavior, and per-consumer cursors; overkill if you only ever need one client per job

### E. Poll the status from Redis (simplest, drops push entirely)

Since the job already writes state to Redis (`state:{job_id}`), write a `progress` field/`status` key as the job advances, and have the frontend poll `GET /state/{job_id}` every ~1s.

- **Pros:** dead simple; works everywhere including multi-worker; nothing to clean up; the status is inspectable even *after* the job finishes
- **Cons:** latency up to poll interval; extra request churn; not "real-time" push — but for a few status stages, polling every second is honestly fine

### F. SSE-only (keep `/stream`, drop WS)

- **Pros:** `EventSource` auto-reconnects (fixes the reconnect problem for free); simpler than WS; works through proxies without upgrade headers
- **Cons:** one-way only — fine for progress, but if you ever stream mid-run chat/messages *from* the client, you need a second channel

### G. A real message broker (RabbitMQ / NATS / Kafka)

- **Pros:** durable, multi-consumer groups, replay, DLQs
- **Cons:** massively overkill — you have ~7 status messages per job and one client per job

## Comparison

| | In-memory Queue (current) | Direct WS push | Redis Pub/Sub | Redis Streams | Poll Redis | SSE only |
|---|---|---|---|---|---|---|
| Multi-worker / multi-instance | ❌ | ❌ | ✅ | ✅ | ✅ | ❌ |
| Multiple clients per job | ❌ | ❌ | ✅ | ✅ | ✅ | ❌ |
| Reconnect / late join replay | ⚠️ partial | ❌ | ❌ | ✅ | ✅ | ✅ (EventSource) |
| Job survives disconnect | ✅ | ❌ | ✅ | ✅ | ✅ | ✅ |
| No new infra | ✅ | ✅ | ❌ (have it) | ❌ (have it) | ❌ (have it) | ✅ |
| Complexity | low | lowest | low-med | med | lowest | low |

## Recommendation

Given you already run Redis (Upstash) for state/report storage:

- **If you only ever have one client per job and stay single-process:** your current `asyncio.Queue` is genuinely fine — just delete the unused `/stream` endpoint.
- **If there's any chance of multiple workers, reconnects, or late-joining clients:** switch to **Redis Pub/Sub** as the direct swap (same shape as your queue, small change), and move to **Redis Streams** only if you actually need replay — which for progress updates is rarely worth it.
- **Simplest defensible option:** keep the queue, since the real constraint in your system isn't the event channel — it's that your background job already writes progress-relevant state into Redis, so a poll of `GET /state/{job_id}` would be the zero-infra alternative that also fixes the "client connected after job finished" edge case.

**why we use asyncio.create_task to start the pipeline not asyncio.run**

