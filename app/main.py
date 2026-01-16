from app.agents.quant_agent import QuantAgent
from app.agents.news_agent import NewsAgent
from app.agents.synthesizer import Synthesizer
# from app.agents.critic import Critic
from app.router.intent_router import route
from app.state.schema import AgentState
from app.state.store import save_state
import uuid, asyncio
import logging

async def safe_run(agent, state_id, name):
    logger = logging.getLogger(__name__)
    logger.info(f"Starting safe_run for agent: {name}")
    try:
        await agent.run(state_id)
        logger.info(f"Agent {name} completed successfully")
    except Exception as e:
        logger.error(f"Error in agent {name}: {str(e)}")
        await save_state(state_id,{f"{name}_error":str(e)})


async def main():
    logger = logging.getLogger(__name__)
    logger.info("Starting main function")
    state_id = str(uuid.uuid4())
    logger.info(f"Generated state_id: {state_id}")
    query = input("Query: ")
    logger.info(f"User query: {query}")
    state = AgentState(task=query)

    await save_state(state_id,state)
    logger.info("State saved successfully")

    tasks = route(query)
    logger.info(f"Tasks to execute: {tasks}")
    agent_jobs = []

    if "quant" in tasks:
        logger.info("Adding QuantAgent to agent_jobs")
        agent_jobs.append(QuantAgent.run(state.id))

    if "news" in tasks:
        logger.info("Adding NewsAgent to agent_jobs")
        agent_jobs.append(NewsAgent.run(state.id))

    if agent_jobs:
        logger.info("Executing agent jobs")
        await asyncio.gather(*agent_jobs)
        logger.info("All agent jobs completed")

    logger.info("Running Synthesizer")
    await Synthesizer.run(state_id)
    logger.info("Synthesizer completed")


if __name__ == "__main__":
    asyncio.run(main())