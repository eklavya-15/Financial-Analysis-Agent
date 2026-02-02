from app.agents.quant_agent import QuantAgent
from app.agents.news_agent import NewsAgent
from app.agents.synthesizer_agent import Synthesizer
from app.agent_router.intent_router import route
from app.state.schema import AgentState
from app.state.store import save_state, load_state
import asyncio
from app.stream import streams

async def run_agent_job_nostream(state_id: str, query: str):
    # Initialize state
    state = AgentState(task=query,state="initialized")
    await save_state(state_id, state)

    # Routing
    tasks = await route(query, state_id)

    agent_jobs = []

    if "quant" in tasks:
        agent_jobs.append(QuantAgent().run(state_id))

    if "news" in tasks:
        agent_jobs.append(NewsAgent().run(state_id))

    if agent_jobs:
        await asyncio.gather(*agent_jobs)

    # Synthesis
    await Synthesizer().run(state_id)

    # Finalize
    state = await load_state(state_id)
    state["status"] = "done"
    await save_state(state_id, state)


async def run_agent_job(state_id: str, query: str):

    if state_id not in streams:
        streams[state_id] = asyncio.Queue()
        
    queue = streams[state_id]


    # await queue.put({"type": "status", "message": "Job initialized"})
    # await asyncio.sleep(1)

    # await queue.put({"type": "status", "message": "Routing"})
    # await asyncio.sleep(1)

    # await queue.put({"type": "agent", "message": "Quant agent started"})
    # await asyncio.sleep(1)

    # await queue.put({"type": "agent", "message": "News agent started"})
    # await asyncio.sleep(1)

    # await queue.put({"type": "done", "message": "Completed"})
    
    # Initialize state
    state = AgentState(task=query, state="initialized")
    await save_state(state_id, state)
    await queue.put({
        "type": "status",
        "stage": "init",
        "message": "Job initialized"
    })

    # Routing
    await queue.put({
        "type": "status",
        "stage": "routing",
        "message": "Routing query to agents"
    })
    tasks = await route(query, state_id)

    agent_jobs = []

    if "quant" in tasks:
        await queue.put({
            "type": "agent_start",
            "agent": "quant",
            "message": "Quant agent started"
        })
        agent_jobs.append(QuantAgent().run(state_id))

    if "news" in tasks:
        await queue.put({
            "type": "agent_start",
            "agent": "news",
            "message": "News agent started"
        })
        agent_jobs.append(NewsAgent().run(state_id))

    if agent_jobs:
        await asyncio.gather(*agent_jobs)

    await queue.put({
        "type": "status",
        "stage": "synthesis",
        "message": "Synthesizing final report"
    })
    await asyncio.sleep(0.5)

    # Synthesis
    await Synthesizer().run(state_id)
    await queue.put({
        "type": "status",
        "stage": "finalizing",
        "message": "Finalizing job"
    })

    # Finalize
    state = await load_state(state_id)
    state["status"] = "done"
    await save_state(state_id, state)

    await queue.put({
        "type": "done",
        "message": "Report generation completed"
    })
    
    # Cleanup: Close the stream
    await close_stream(state_id)



async def close_stream(state_id: str):
    """Close and cleanup the stream for a job."""
    if state_id in streams:
        queue = streams.pop(state_id)
        # Put a sentinel to wake up any waiting consumers
        await queue.put(None)

