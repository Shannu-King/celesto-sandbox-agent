"""Application configuration loaded from environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    celesto_provider: str
    celesto_api_key: str
    celesto_base_url: str
    celesto_snapshot_id: str
    celesto_network_policy: str
    celesto_timeout_s: int
    llm_api_key: str
    llm_model: str
    database_url: str
    api_port: int
    log_level: str
    sandbox_log_path: str
    sandbox_image: str


def get_settings() -> Settings:
    return Settings(
        celesto_provider=os.getenv("CELESTO_PROVIDER", "local"),
        celesto_api_key=os.getenv("CELESTO_API_KEY", "celesto_placeholder_api_key_change_me"),
        celesto_base_url=os.getenv("CELESTO_BASE_URL", "https://api.celesto.ai/v1"),
        celesto_snapshot_id=os.getenv("CELESTO_SNAPSHOT_ID", "snap-python312-base"),
        celesto_network_policy=os.getenv("CELESTO_NETWORK_POLICY", "restricted-egress"),
        celesto_timeout_s=int(os.getenv("CELESTO_TIMEOUT_S", "30")),
        llm_api_key=os.getenv("LLM_API_KEY", "llm_placeholder_api_key_change_me"),
        llm_model=os.getenv("LLM_MODEL", "gemini-2.5-flash"),
        database_url=os.getenv(
            "DATABASE_URL",
            "postgresql://celesto:celesto_local_dev_password@ledger:5432/celesto_ledger",
        ),
        api_port=int(os.getenv("API_PORT", "8080")),
        log_level=os.getenv("LOG_LEVEL", "INFO"),
        sandbox_log_path=os.getenv("SANDBOX_LOG_PATH", "logs/commands.jsonl"),
        sandbox_image=os.getenv("SANDBOX_IMAGE", "python:3.12-slim"),
    )
