from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "sqlite:///./ledgerline.db"
    redis_url: str = "redis://localhost:6379/0"

    # "arq" pushes jobs to Redis for the worker; "inline" runs extraction in-process
    # (used by tests and single-process local dev).
    queue_backend: Literal["arq", "inline"] = "arq"

    storage_backend: Literal["s3", "local"] = "s3"
    local_storage_dir: str = "./.storage"
    s3_bucket: str = "ledgerline-documents"
    s3_endpoint_url: str | None = None  # set for S3Mock / LocalStack
    aws_region: str = "us-east-1"

    # "gemini" calls Google Gemini (free AI Studio key), "anthropic" calls Claude,
    # "heuristic" is a regex baseline that needs no API key.
    extractor: Literal["gemini", "anthropic", "heuristic"] = "gemini"

    gemini_api_key: str | None = None  # GEMINI_API_KEY, from aistudio.google.com
    gemini_model: str = "gemini-3.1-flash-lite"  # works on the free tier
    gemini_max_tokens: int = 32768  # thinking tokens count against this too

    llm_model: str = "claude-opus-5-5"
    llm_effort: Literal["low", "medium", "high", "xhigh", "max"] = "medium"
    llm_max_tokens: int = 16000

    max_upload_mb: int = 25
    cors_origins: str = "http://localhost:3000"


@lru_cache
def get_settings() -> Settings:
    return Settings()
