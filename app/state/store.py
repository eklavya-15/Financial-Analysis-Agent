import json
from pathlib import Path
from app.state.schema import AgentState
import logging

STATE_DIR = Path("state")
STATE_DIR.mkdir(exist_ok=True)
logger = logging.getLogger(__name__)
logger.info(f"State directory initialized at: {STATE_DIR}")

async def save_state(state_id: str, state: AgentState):
    logger.info(f"Saving state for state_id: {state_id}")
    with open(STATE_DIR / f"{state_id}.json", "w") as f:
        await json.dump(state, f, indent=2)
    logger.info(f"State saved successfully for state_id: {state_id}")

async def load_state(state_id: str) -> AgentState:
    logger.info(f"Loading state for state_id: {state_id}")
    with open(STATE_DIR / f"{state_id}.json") as f:
        state = await json.load(f)
    logger.info(f"State loaded successfully for state_id: {state_id}")
    return state
