from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime settings. Secrets come from the environment, never from code."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore", populate_by_name=True)

    environment: Literal["development", "test", "production"] = "development"
    database_url: str = "postgresql+asyncpg://patchpilot:patchpilot@localhost:5432/patchpilot"
    checkpoint_database_url: str = "postgresql://patchpilot:patchpilot@localhost:5432/patchpilot"
    cors_origins: str = "http://localhost:3000"
    workspace_root: str = "var/workspaces"
    sandbox_backend: Literal["docker", "local"] = "docker"
    sandbox_image: str = "patchpilot-sandbox:base"
    max_runs_per_hour: int = 10
    max_run_steps: int = 40
    max_run_tokens: int = 200_000
    max_run_seconds: int = 600
    max_cost_usd: float = 2.0
    max_diff_lines: int = 200
    max_diff_bytes: int = 20_000
    cost_per_million_input_tokens: float = 0.0
    cost_per_million_output_tokens: float = 0.0
    llm_provider: str = ""
    llm_model: str = ""
    llm_api_key: str = ""
    eval_call_limit: int = 0
    github_app_id: str = ""
    github_app_private_key: str = ""
    github_webhook_secret: str = ""
    supabase_url: str = ""
    supabase_jwt_aud: str = "authenticated"
    dev_auth_secret: str = Field(default="dev-only-change-me")
    prompt_version: str = "v1"

    @property
    def cors_origin_list(self) -> list[str]:
        return [item.strip() for item in self.cors_origins.split(",") if item.strip()]

    def dev_auth_allowed(self) -> bool:
        return self.environment == "development"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()


def sync_database_url(url: str) -> str:
    """Alembic uses a synchronous psycopg URL. The API uses asyncpg."""
    if url.startswith("postgresql+asyncpg://"):
        return "postgresql+psycopg://" + url.removeprefix("postgresql+asyncpg://")
    if url.startswith("postgresql+psycopg://"):
        return url
    if url.startswith("postgresql://"):
        return "postgresql+psycopg://" + url.removeprefix("postgresql://")
    return url
