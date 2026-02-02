import json
from pathlib import Path
from app.state.schema import AgentState
from dataclasses import asdict
import logging

STATE_DIR = Path("temp_states")
STATE_DIR.mkdir(exist_ok=True)
logger = logging.getLogger(__name__)

async def save_state(state_id: str, state):
    with open(STATE_DIR / f"{state_id}.json", "w") as f:
        if isinstance(state, AgentState):
            json.dump(asdict(state), f, indent=2)
        else:
            json.dump(state, f, indent=2)

async def load_state(state_id: str):
    with open(STATE_DIR / f"{state_id}.json") as f:
        state = json.load(f)
    return state
