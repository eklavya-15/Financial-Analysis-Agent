from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
import uuid, asyncio, json
from app.api.api import run_agent_job
from app.state.store import load_state
from app.stream import streams
from fastapi.responses import StreamingResponse

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.post("/run")
async def run(query: str):
    state_id = str(uuid.uuid4())
    print(f"Starting job with ID: {state_id}")

    if state_id not in streams:
        streams[state_id] = asyncio.Queue()
    
    # this makes agent job run in background
    asyncio.create_task(run_agent_job(state_id, query))
    return {"job_id": state_id}


@app.get("/state/{job_id}")
async def get_state(job_id: str):
    return await load_state(job_id)


@app.get("/report/{job_id}")
async def get_report(job_id: str):
    state = await load_state(job_id)
    return {
        "job_id": job_id,
        "draft_report": state.get("draft_report", "")
    }


@app.get("/stream/{job_id}")
async def stream(job_id: str):
    if job_id not in streams:
        streams[job_id] = asyncio.Queue()
    queue = streams[job_id]

    async def event_generator():
        while True:
            data = await queue.get()
            yield f"data: {json.dumps(data)}\n\n"

            if data.get("type") == "done":
                break

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",  
        }
    )
