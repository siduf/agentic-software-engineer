"""Centralized configuration with environment variable and runtime override support."""
from __future__ import annotations

import os

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    google_api_key: str | None = None
    groq_api_key: str | None = None
    xai_api_key: str | None = None
    openai_api_key: str | None = None

    primary_llm: str = "gemini"
    review_llm: str = "groq"

    gemini_model: str = "gemini-3.5-flash-lite"
    groq_model: str = "openai/gpt-oss-120b"
    grok_model: str = "grok-4.1-fast"

    artifacts_dir: str = "./artifacts"
    max_review_retries: int = 1
    mock_llm: bool = False
    fallback_to_replay_on_error: bool = True

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    def is_mock_enabled(self) -> bool:
        env_val = os.getenv("MOCK_LLM")
        if env_val is not None:
            return env_val.strip().lower() in ("1", "true", "yes", "on")
        return self.mock_llm


settings = Settings()
