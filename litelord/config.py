"""Centralised settings loaded from environment / .env file."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # GitHub
    github_webhook_secret: str = ""
    github_app_id: str = ""
    github_app_private_key_path: Path = Path("./secrets/github-app.pem")
    github_installation_id: str = ""
    github_token: str = ""  # dev-only PAT fallback

    # LLM
    openai_api_key: str = ""
    anthropic_api_key: str = ""
    default_llm_provider: str = "openai"
    default_llm_model: str = "gpt-4o"

    # Redis / Celery
    redis_url: str = "redis://localhost:6379/0"
    celery_broker_url: str = "redis://localhost:6379/0"
    celery_result_backend: str = "redis://localhost:6379/1"

    # Langfuse
    langfuse_public_key: str = ""
    langfuse_secret_key: str = ""
    langfuse_host: str = "https://cloud.langfuse.com"

    # Sandbox constraints (Python-native subprocess sandbox — no Docker required)
    sandbox_timeout_seconds: int = 30
    sandbox_memory_limit_mb: int = 512       # advisory; enforced via cgroups in prod
    sandbox_max_file_size_mb: int = 10       # max size of any single file copied into sandbox

    # Agent constraints
    max_fix_iterations: int = 4
    max_tokens_per_run: int = 50_000

    # App
    log_level: str = "INFO"
    environment: str = "development"

    @property
    def is_production(self) -> bool:
        return self.environment == "production"

    @property
    def github_app_private_key(self) -> str:
        """Read the PEM file content lazily."""
        p = self.github_app_private_key_path
        if p.exists():
            return p.read_text()
        return ""


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
