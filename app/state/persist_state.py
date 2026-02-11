# app/state/persist.py
import json, asyncio
from pathlib import Path
from datetime import date, datetime
from app.state.schema_state import AgentState
from dataclasses import is_dataclass, asdict

STATE_DIR = Path("temp_states")
STATE_DIR.mkdir(exist_ok=True)

def _default_json_encoder(obj):
    if isinstance(obj, (date, datetime)):
        return obj.isoformat()
    raise TypeError(f"Object of type {obj.__class__.__name__} is not JSON serializable")

def _serialize_state(state: AgentState):
    if hasattr(state, "model_dump"):          # Pydantic v2
        return state.model_dump()
    if is_dataclass(state):                   # Dataclass (correct)
        return asdict(state)
    return state                             # already a dict

def _write_to_disk(state_id: str, state: AgentState):
    with open(STATE_DIR / f"{state_id}.json", "w") as f:
        json.dump(
            _serialize_state(state),
            f,
            separators=(",", ":"),
            default=_default_json_encoder
        )

async def save_persist_state_disk(state_id: str, state: AgentState):
    await asyncio.to_thread(_write_to_disk, state_id, state)

async def get_persist_state_disk(state_id: str) -> dict:
    """Get final persisted state from temp_states directory"""
    state_file = STATE_DIR / f"{state_id}.json"
    if not state_file.exists():
        return {"error": "State not exists"}
    with open(state_file, "r") as f:
        return json.load(f)
