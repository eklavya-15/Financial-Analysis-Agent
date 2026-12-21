from typing import Any, Dict, Optional
from app.persistence.redis_store import RedisStateStore, RedisReportStore
from app.schemas.schema_state import AgentState
from app.schemas.schema_report import ReportSchema

STATE_STORE = RedisStateStore()
REPORT_STORE = RedisReportStore()

# State
async def save_state(state_id: str, state: AgentState) -> None:
    await STATE_STORE.save(state_id, state) 

async def get_state(state_id: str) -> AgentState | None:
    return await STATE_STORE.get(state_id)

async def delete_state(state_id: str) -> None:
    await STATE_STORE.delete(state_id)


# Report
async def save_report(state_id: str, report: dict[str, Any]) -> None:
    await REPORT_STORE.save(state_id, report)

async def get_report(state_id: str) -> dict[str, Any] | None:
    return await REPORT_STORE.get(state_id)

async def delete_report(state_id: str) -> None:
    await REPORT_STORE.delete(state_id)
