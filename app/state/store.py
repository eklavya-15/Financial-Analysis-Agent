from app.state.memory import STATE
from app.state.schema_state import AgentState

async def save_state(state_id: str, state: AgentState):
    """Save state to memory only"""
    STATE[state_id] = state

async def load_state(state_id: str) -> AgentState | None:
    """Load state from memory"""
    return STATE.get(state_id)

def delete_state(state_id: str):
    """Clean up state when job is done"""
    STATE.pop(state_id, None)