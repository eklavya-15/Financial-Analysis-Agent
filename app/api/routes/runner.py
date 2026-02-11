from datetime import date
from app.agents.quant_agent import QuantAgent
from app.agents.news_agent import NewsAgent
from app.agents.synthesizer_agent import Synthesizer
from app.agent_router.intent_router import route
from app.state.persist_report import persist_report
from app.state.schema_state import AgentState
from app.state.persist_state import save_persist_state_disk
from app.state.store import save_state, load_state, delete_state
import asyncio
from app.stream import streams

async def run_agent_job_nostream(state_id: str, query: str):
    # Initialize state
    state = AgentState(task=query,state="initialized")
    state.conversation_context = {
        "meta": {
            "generated_at": date.today(),
            "scope": "US equities",
            "data_freshness_days": 180
        },
        "companies": {},
        "financial_metrics": {},
        "news_events": {},
        "analyst_judgements": {}
    }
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
    state.status = "done"
    await save_state(state_id, state)
    
    await save_persist_state_disk(state_id, state)              # full internal state
    await persist_report(state_id, state.draft_report) # clean product output

async def run_agent_job(state_id: str, query: str):
    queue = streams.get(state_id)
    
    if not queue:
        print(f"Error: No queue found for state_id {state_id}")
        return
    
    try:
        # Initialize
        state = AgentState(task=query, state="initialized")
        state.conversation_context = {
            "meta": {
                "generated_at": date.today(),
                "scope": "US equities",
                "data_freshness_days": 180
            },
            "companies": {},
            "financial_metrics": {},
            "news_events": {},
            "analyst_judgements": {}
        }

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
            "message": f"Report completed",  
        })

        await queue.put({"type": "done", "message": "Job finished"})

        await save_persist_state_disk(state_id, state)              # full internal state
        await persist_report(state_id, state.draft_report) # clean product output

        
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
    
