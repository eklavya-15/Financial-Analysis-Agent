import json
from pathlib import Path
from app.state.schema import AgentState
import logging

STATE_DIR = Path("state")
STATE_DIR.mkdir(exist_ok=True)
logger = logging.getLogger(__name__)

async def save_state(state_id: str, state: AgentState):
    with open(STATE_DIR / f"{state_id}.json", "w") as f:
        json.dump(state, f, indent=2)

async def load_state(state_id: str) -> AgentState:
    with open(STATE_DIR / f"{state_id}.json") as f:
        state = json.load(f)
    return state
