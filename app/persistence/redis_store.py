import json
from typing import Any, Dict
from app.schemas.schema_state import AgentState
from app.persistence.base import json_default, serialize_dataclass_or_return
from app.utils.redis_upstash import get_redis_client


class RedisStateStore:
    def __init__(self):
        self._redis = get_redis_client()

    async def save(self, state_id: str, state: Any) -> None:
        payload = json.dumps(
            serialize_dataclass_or_return(state),
            default=json_default,
            separators=(",", ":"),
        )
        await self._redis.set(f"state:{state_id}", payload, ex=86400)

    async def get(self, state_id: str) -> AgentState | None:
        data = await self._redis.get(f"state:{state_id}")
        if not data:
            return None

        state_dict = json.loads(data)
        return AgentState(**state_dict)

    async def delete(self, state_id: str) -> None:
        await self._redis.delete(f"state:{state_id}")


class RedisReportStore:
    def __init__(self):
        self._redis = get_redis_client()

    async def save(self, state_id: str, report: Any) -> None:
        payload = json.dumps(
            serialize_dataclass_or_return(report),
            default=json_default,
            separators=(",", ":"),
        )
        await self._redis.set(f"report:{state_id}", payload, ex=604800)

    async def get(self, state_id: str) -> Dict[str, Any] | None:
        data = await self._redis.get(f"report:{state_id}")
        return json.loads(data) if data else None

    async def delete(self, state_id: str) -> None:
        await self._redis.delete(f"report:{state_id}")