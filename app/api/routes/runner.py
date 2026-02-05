from app.agents.quant_agent import QuantAgent
from app.agents.news_agent import NewsAgent
from app.agents.synthesizer_agent import Synthesizer
from app.agent_router.intent_router import route
from app.state.schema import AgentState
from app.state.persist import persist_state
from app.state.store import save_state, load_state, delete_state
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

async def run_agent_job_org(state_id: str, query: str):
        
    queue = streams.get(state_id)

    # Initialize state
    state = AgentState(task=query, state="initialized")
    await save_state(state_id, state)
    await queue.put({
        "type": "status",
        "stage": "init",
        "message": "Job initialized"
    })
    await asyncio.sleep(1)

    # Routing
    await queue.put({
        "type": "status",
        "stage": "routing",
        "message": "Routing query to agents"
    })
    tasks = await route(query, state_id)
    await asyncio.sleep(1)

    agent_jobs = []

    if "quant" in tasks:
        await queue.put({
            "type": "agent_start",
            "agent": "quant",
            "message": "Quant agent started"
        })
        # agent_jobs.append(QuantAgent().run(state_id))
        await asyncio.sleep(1)

    if "news" in tasks:
        await queue.put({
            "type": "agent_start",
            "agent": "news",
            "message": "News agent started"
        })
        agent_jobs.append(NewsAgent().run(state_id))
        await asyncio.sleep(1)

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
    state.status = "done"
    await save_state(state_id, state)

    await queue.put({
        "type": "done",
        "message": f"Report generation completed \n\n\n{state.draft_report[:500]}..."  # Send a preview of the report in the message
    })

async def run_agent_job(state_id: str, query: str):
    queue = streams.get(state_id)
    
    if not queue:
        print(f"Error: No queue found for state_id {state_id}")
        return
    
    try:
        # Initialize
        state = AgentState(task=query, state="initialized")
        await save_state(state_id, state)
        await queue.put({"type": "status", "stage": "init", "message": "Job initialized"})
        await asyncio.sleep(0.5)

        # Routing
        await queue.put({"type": "status", "stage": "routing", "message": "Routing query to agents"})
        tasks = await route(query, state_id)
        await queue.put({"type": "status", "stage": "routing", "message": f"Agents: {', '.join(tasks)}"})
        await asyncio.sleep(0.5)

        agent_jobs = []
        
        if "quant" in tasks:
            await queue.put({"type": "agent_start", "agent": "quant", "message": "Quant agent started"})
            agent_jobs.append(QuantAgent().run(state_id))
            
        if "news" in tasks:
            await queue.put({"type": "agent_start", "agent": "news", "message": "News agent started"})
            agent_jobs.append(NewsAgent().run(state_id))

        if agent_jobs:
            await queue.put({"type": "status", "stage": "processing", "message": f"Running {len(agent_jobs)} agent(s)"})
            await asyncio.gather(*agent_jobs, return_exceptions=True)
            await queue.put({"type": "status", "stage": "processing", "message": "All agents completed"})

        # Synthesis
        await queue.put({"type": "status", "stage": "synthesis", "message": "Synthesizing report"})
        await Synthesizer().run(state_id)

        # Finalize
        state = await load_state(state_id)
        state.state = "Finalizing"
        await save_state(state_id, state)

        # Send result
        draft_report = state.draft_report if hasattr(state, 'draft_report') else "No report"
        await queue.put({
            "type": "result",
            "stage": "completed",
            "message": f"Report completed {draft_report[:500]}...",  
        })

        await queue.put({"type": "done", "message": "Job finished"})

        await persist_state(state_id, state)
        
    except Exception as e:
        print(f"Error: {e}")
        import traceback
        traceback.print_exc()
        
        await queue.put({"type": "error", "message": f"Failed: {str(e)}"})
        await queue.put({"type": "done", "message": "Job terminated"})
    
    finally:
        await asyncio.sleep(1)
        streams.pop(state_id, None)
        delete_state(state_id)
        print(f"✓ Cleaned up job {state_id}")
    
