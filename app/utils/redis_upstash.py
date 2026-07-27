from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict
from redis.asyncio import Redis


class Settings(BaseSettings):
    UPSTASH_REDIS_URL: str

    model_config = SettingsConfigDict(
        env_file=".env",
        extra="ignore",
    )


settings = Settings()


@lru_cache
def get_redis_client() -> Redis:
    return Redis.from_url(
        settings.UPSTASH_REDIS_URL,
        decode_responses=True,
    )