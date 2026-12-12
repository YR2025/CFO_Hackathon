from __future__ import annotations

import base64
import hashlib
from functools import lru_cache
from pathlib import Path
from typing import List

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = Field(default="development")
    app_name: str = Field(default="SmartLedger")
    api_v1_prefix: str = Field(default="/api/v1")
    log_level: str = Field(default="INFO")
    cors_origins: str = Field(default="http://localhost:5173,http://127.0.0.1:5173")

    # Local-First Architecture Mode (default: strictly local, never cloud fallback)
    smartledger_deployment_mode: str = Field(default="local")

    database_url: str = Field(
        default="sqlite:///./storage/smartledger_dev.db",
        description="PostgreSQL URL for production (postgresql+psycopg://...) or SQLite for local quick-start",
    )

    jwt_secret_key: str = Field(default="smartledger-local-dev-jwt-secret-change-in-production")
    jwt_algorithm: str = Field(default="HS256")
    access_token_expire_minutes: int = Field(default=720)

    encryption_key: str = Field(default="")

    upload_dir: str = Field(default="./storage/uploads")
    backup_dir: str = Field(default="./storage/backups")
    max_upload_size_mb: int = Field(default=25)
    auto_seed_demo: bool = Field(default=True)

    # Local AI (Ollama) Configuration - Resource-Efficient Defaults for 8GB RAM CPU Dev
    local_ai_enabled: bool = Field(default=False)
    local_ai_required_on_startup: bool = Field(default=False)
    local_ai_provider: str = Field(default="ollama")
    local_ai_base_url: str = Field(default="http://127.0.0.1:11434")
    local_ai_model: str = Field(default="qwen2.5:1.5b")
    local_ai_timeout_seconds: int = Field(default=45)
    local_ai_max_concurrency: int = Field(default=1)
    local_ai_num_ctx: int = Field(default=2048)
    local_ai_num_predict: int = Field(default=512)
    local_ai_keep_alive: str = Field(default="2m")
    local_ai_max_sample_rows: int = Field(default=5)
    local_ai_allow_private_lan: bool = Field(default=True)

    # CFO Agent Runtime Limits & Feature Flags (v1.3)
    cfo_agent_strict_facts: bool = Field(default=True)
    cfo_agent_computed_stances: bool = Field(default=True)
    cfo_agent_max_steps: int = Field(default=6)
    cfo_agent_max_tool_calls: int = Field(default=24)
    cfo_agent_max_llm_calls: int = Field(default=10)
    cfo_agent_run_timeout_seconds: int = Field(default=300)
    cfo_agent_llm_call_timeout_seconds: int = Field(default=45)
    cfo_agent_llm_retries: int = Field(default=1)
    cfo_agent_boardroom_llm_rounds: int = Field(default=2)
    cfo_agent_prompt_max_tokens: int = Field(default=1100)
    cfo_agent_num_ctx: int = Field(default=2048)
    cfo_agent_tool_output_max_chars: int = Field(default=12000)
    cfo_agent_demo_mode: bool = Field(default=False)
    cfo_agent_default_language: str = Field(default="en")
    cfo_agent_default_revenue_coefficient: str = Field(default="0")
    cfo_agent_growth_revenue_coefficient: str | None = Field(default=None)
    cfo_agent_mc_robust_sigma: bool = Field(default=False)

    @property
    def cors_origin_list(self) -> List[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def upload_path(self) -> Path:
        path = Path(self.upload_dir)
        path.mkdir(parents=True, exist_ok=True)
        return path

    @property
    def backup_path(self) -> Path:
        path = Path(self.backup_dir)
        path.mkdir(parents=True, exist_ok=True)
        return path

    def get_fernet_key_bytes(self) -> bytes:
        raw = self.encryption_key.strip()
        if raw and not raw.startswith("CHANGE_ME"):
            return raw.encode("utf-8")
        # Deterministic dev fallback derived from jwt_secret_key; production must set ENCRYPTION_KEY.
        digest = hashlib.sha256(self.jwt_secret_key.encode("utf-8")).digest()
        return base64.urlsafe_b64encode(digest)


@lru_cache
def get_settings() -> Settings:
    return Settings()
