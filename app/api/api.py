from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
import uuid, asyncio, json
from app.agents.conversation_agent import ConversationAgent
from app.api.routes.runner import run_agent_job
from app.persistence.api import get_state, get_report
from app.stream import streams
from fastapi.responses import StreamingResponse
from fastapi import WebSocket, WebSocketDisconnect
from app.utils.notif import notify

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://localhost:8000", "http://localhost:8080", "https://www.finsight-ai.xyz", "http://localhost:8081", "https://financial-analysis-agent-frontend.vercel.app"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.post("/run")
async def run(query: str):
    state_id = str(uuid.uuid4())
    print(f"Starting job with ID: {state_id}")
    notify("FinsightAI Used", f"Query: {query}")

    if state_id not in streams:
        streams[state_id] = asyncio.Queue()
    
    asyncio.create_task(run_agent_job(state_id, query))
    return {"job_id": state_id}


@app.get("/state/{job_id}")
async def get_temp_state_redis(job_id: str):
    return await get_state(job_id)


@app.get("/report/{state_id}")
async def report(state_id: str):
    return await get_report(state_id)

    
@app.get("/chat/{job_id}")
async def chat(job_id: str, query: str):
    return await ConversationAgent().run(job_id, query)


@app.websocket("/ws/{job_id}")
async def websocket_endpoint(ws: WebSocket, job_id: str):
    await ws.accept()

    # Wait for queue to be created (with timeout)
    max_wait = 5  # seconds
    waited = 0
    while job_id not in streams and waited < max_wait:
        await asyncio.sleep(0.1)
        waited += 0.1

    if job_id not in streams:
        await ws.send_json({
            "type": "error",
            "message": "Job not found or timed out"
        })
        await ws.close()
        return

    queue = streams[job_id]

    try:
        while True:
            msg = await queue.get()
            await ws.send_json(msg)

            if msg.get("type") == "done":
                break
    except WebSocketDisconnect:
        pass
    finally:
        # Cleanup
        streams.pop(job_id, None)

# @app.get("/stream/{job_id}")
# async def stream(job_id: str):
#     if job_id not in streams:
#         streams[job_id] = asyncio.Queue()
#     queue = streams[job_id]

#     async def event_generator():
#         while True:
#             data = await queue.get()
#             yield (f"data: {json.dumps(data)}\n\n").encode("utf-8")
#             await asyncio.sleep(0)

#             if data.get("type") == "done":
#                 break

#     return StreamingResponse(
#         event_generator(),
#         media_type="text/event-stream",
#         headers={
#             "Cache-Control": "no-cache",
#             "Connection": "keep-alive",
#             "X-Accel-Buffering": "no",  
#         }
#     )
