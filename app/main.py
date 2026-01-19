from app.agents.quant_agent import QuantAgent
from app.agents.news_agent import NewsAgent
from app.agents.synthesizer import Synthesizer
# from app.agents.critic import Critic
from app.router.intent_router import route
from app.state.schema import AgentState
from app.state.store import save_state, load_state
import uuid, asyncio

async def main():
    state_id = str(uuid.uuid4())
    query =  "Compare Tata Motora and Suzuki India financial performance and outlook."
    state = AgentState(task=query)

    await save_state(state_id,state)

    tasks = await route(query,state_id)
    agent_jobs = []

    if "quant" in tasks:
        agent_jobs.append(QuantAgent().run(state_id))

    if "news" in tasks:
        agent_jobs.append(NewsAgent().run(state_id))

    if agent_jobs:
        await asyncio.gather(*agent_jobs)

    # before_state = await load_state(state_id)
    # print(before_state)

    await Synthesizer().run(state_id)

    updated_state = await load_state(state_id)
    print(updated_state["draft_report"])



if __name__ == "__main__":
    asyncio.run(main())