"""Environment-based application settings."""

from __future__ import annotations

import os
from dataclasses import dataclass

from dotenv import load_dotenv

load_dotenv()


@dataclass(frozen=True)
class Settings:
    app_env: str = os.getenv("APP_ENV", "development")
    database_url: str = os.getenv("DATABASE_URL", "sqlite:///./data/context_memory.db")
    openai_api_key: str = os.getenv("OPENAI_API_KEY", "")
    app_access_password: str = os.getenv("APP_ACCESS_PASSWORD", "")
    openai_model: str = os.getenv("OPENAI_MODEL", "gpt-6.2-sol")
    embedding_model: str = os.getenv("OPENAI_EMBEDDING_MODEL", "text-embedding-3-small")
    cookie_name: str = os.getenv("SESSION_COOKIE_NAME", "cma_session")
    cookie_secure: bool = os.getenv("COOKIE_SECURE", "false").lower() == "true"
    max_history_messages: int = int(os.getenv("MAX_HISTORY_MESSAGES", "12"))
    max_memories_per_session: int = int(os.getenv("MAX_MEMORIES_PER_SESSION", "500"))


settings = Settings()
