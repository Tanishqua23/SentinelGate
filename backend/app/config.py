from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="AEGIS_", env_file=".env")

    jwt_secret: str = "dev-secret-change-me"
    jwt_algorithm: str = "HS256"
    jwt_ttl_minutes: int = 60
    database_url: str = "sqlite:///./aegis.db"
    redis_url: str = "redis://localhost:6379/0"
    rate_limit_requests: int = 30
    rate_limit_window_seconds: int = 60
    cache_ttl_seconds: int = 300
    embedding_dim: int = 256
    cors_origins: str = "http://localhost:5173"


@lru_cache
def get_settings() -> Settings:
    return Settings()
