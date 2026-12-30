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
    llm_provider: str = os.getenv("LLM_PROVIDER", "openai-compatible").lower()
    llm_api_key: str = os.getenv("LLM_API_KEY", os.getenv("OPENAI_API_KEY", ""))
    llm_base_url: str = os.getenv("LLM_BASE_URL", "")
    app_access_password: str = os.getenv("APP_ACCESS_PASSWORD", "")
    llm_model: str = os.getenv("LLM_MODEL", os.getenv("OPENAI_MODEL", "gpt-6.2-sol"))
    ollama_model: str = os.getenv("OLLAMA_MODEL", "llama3.2")
    embedding_model: str = os.getenv("EMBEDDING_MODEL", os.getenv("OPENAI_EMBEDDING_MODEL", "text-embedding-3-small"))
    @property
    def openai_model(self) -> str:
        return self.llm_model
    cookie_name: str = os.getenv("SESSION_COOKIE_NAME", "cma_session")
    cookie_secure: bool = os.getenv("COOKIE_SECURE", "false").lower() == "true"
    max_history_messages: int = int(os.getenv("MAX_HISTORY_MESSAGES", "12"))
    max_memories_per_session: int = int(os.getenv("MAX_MEMORIES_PER_SESSION", "500"))


settings = Settings()
