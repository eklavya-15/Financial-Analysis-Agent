# app/cli.py
import uuid, asyncio
from app.api.routes.runner import run_agent_job_nostream
from app.persistence.api import get_state

async def main():
    state_id = str(uuid.uuid4())
    query = "Evaluate Walmart financial performance and outlook."

    await run_agent_job_nostream(state_id, query)

    state = await get_state(state_id)
    print(state.draft_report)

if __name__ == "__main__":
    asyncio.run(main())
