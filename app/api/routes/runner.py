import asyncio
from datetime import date
from app.agents.quant_agent import QuantAgent
from app.agents.news_agent import NewsAgent
from app.agents.synthesizer_agent import Synthesizer
from app.agent_router.intent_router import route
from app.persistence.api import delete_report, get_report, save_report, save_state, get_state, delete_state
from app.schemas.schema_state import AgentState
from app.utils.notif import notify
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

    # Routing
    tasks, state2 = await route(query, state_id, state)

    agent_jobs = []

    if "quant" in tasks:
        agent_jobs.append(QuantAgent().run(state_id, state2))

    if "news" in tasks:
        agent_jobs.append(NewsAgent().run(state_id, state2))

    if agent_jobs:
        await asyncio.gather(*agent_jobs)

    state3 = await get_state(state_id)

    # Synthesis
    state4 = await Synthesizer().run(state_id, state3)
    
    await save_state(state_id, state4)              
    await delete_report(state_id)
    await delete_state(state_id)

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

        # wait
        await queue.put({"type": "status", "stage": "initialized", "message": "Job initialized"})
        await asyncio.sleep(0.5)

        # Routing
        await queue.put({"type": "status", "stage": "routing", "message": "Routing query to agents"})
        tasks, state2 = await route(query, state_id, state)
        await asyncio.sleep(0.5)

        # Run agents concurrently
        agent_jobs = []
        
        if "quant" in tasks:
            await queue.put({"type": "status", "stage": "quant", "message": "Quant agent started"})
            agent_jobs.append(QuantAgent().run(state_id, state2))
            
        if "news" in tasks:
            await queue.put({"type": "status", "stage": "news", "message": "News agent started"})
            agent_jobs.append(NewsAgent().run(state_id, state2))

        if agent_jobs:
            await asyncio.gather(*agent_jobs, return_exceptions=True)
            await queue.put({"type": "status", "stage": "processing", "message": "All agents completed"})

        state3 = await get_state(state_id)

        # Synthesis
        await queue.put({"type": "status", "stage": "generating", "message": "Synthesizing report"})
        state4, generated_report = await Synthesizer().run(state_id, state3)

        # Finalize
        state4.state = "Finalizing"
        await save_state(state_id, state4) 

        # Send result
        await queue.put({"type": "status", "stage": "completed", "message": "Report Generated"})

        # Notify me
        await queue.put({"type": "done", "message": "Job finished"})
        summary_snippet = ""
        try:
            if isinstance(generated_report, dict):
                summary_snippet = generated_report.get("summary", "")
            else:
                summary_snippet = getattr(generated_report, "summary", "")
        except Exception:
            summary_snippet = ""
        notify("FinsightAI Ran Successfully", summary_snippet)  

        
    except Exception as e:
        print(f"Error: {e}")
        import traceback
        traceback.print_exc()
        
        await queue.put({"type": "error", "message": f"Failed: {str(e)}"})
        await queue.put({"type": "done", "message": "Job terminated"})
        notify("FinsightAI Job Failed", f"Error: {str(e)}")
    
    finally:
        await asyncio.sleep(1)
        streams.pop(state_id, None)
        await delete_state(state_id)
        print(f"✓ Cleaned up job {state_id}")
    
