# app/state/persist.py
import json, asyncio
from pathlib import Path
from dataclasses import asdict
from app.state.schema import AgentState

STATE_DIR = Path("temp_states")
STATE_DIR.mkdir(exist_ok=True)

def _write_to_disk(state_id: str, state: AgentState):
    with open(STATE_DIR / f"{state_id}.json", "w") as f:
        json.dump(asdict(state), f, separators=(",", ":"))  # no indent!

async def persist_state(state_id: str, state: AgentState):
    await asyncio.to_thread(_write_to_disk, state_id, state)
