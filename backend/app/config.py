"""Runtime configuration for AFTERMATH.

All configuration is environment-based. The product is fully functional with no
external services; AI assistance is an optional enhancement that only activates
when an API key is configured.
"""
from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


class Settings:
    def __init__(self) -> None:
        self.app_name = "AFTERMATH"
        self.engine_version = "1.0.0"
        self.database_url = os.getenv(
            "AFTERMATH_DATABASE_URL", f"sqlite:///{(BASE_DIR / 'aftermath.db').as_posix()}"
        )
        origins = os.getenv(
            "AFTERMATH_CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173"
        )
        self.cors_origins = [o.strip() for o in origins.split(",") if o.strip()]
        # Optional shared-secret protection for the API (empty = local open mode).
        self.api_token = os.getenv("AFTERMATH_API_TOKEN", "").strip()
        self.rate_limit_per_minute = int(os.getenv("AFTERMATH_RATE_LIMIT", "600"))
        # Webhooks are configuration-only. Allow http and internal targets only
        # when explicitly requested (for example, a local test receiver).
        self.allow_insecure_webhooks = os.getenv(
            "AFTERMATH_ALLOW_INSECURE_WEBHOOKS", "false"
        ).strip().lower() in {"1", "true", "yes"}
        # Optional AI provider. OpenAI-compatible chat completions endpoint.
        self.ai_api_key = os.getenv("AFTERMATH_AI_API_KEY", "").strip()
        self.ai_base_url = os.getenv(
            "AFTERMATH_AI_BASE_URL", "https://api.openai.com/v1"
        ).rstrip("/")
        self.ai_model = os.getenv("AFTERMATH_AI_MODEL", "gpt-4o-mini")
        self.ai_timeout = float(os.getenv("AFTERMATH_AI_TIMEOUT", "45"))
        self.demo_graph_version = "demo-university-v1"

    @property
    def ai_enabled(self) -> bool:
        return bool(self.ai_api_key)

    def public_dict(self) -> dict:
        return {
            "app_name": self.app_name,
            "engine_version": self.engine_version,
            "ai_enabled": self.ai_enabled,
            "ai_model": self.ai_model if self.ai_enabled else None,
            "auth_mode": "bearer-token" if self.api_token else "local",
            "rate_limit_per_minute": self.rate_limit_per_minute,
        }


@lru_cache
def get_settings() -> Settings:
    return Settings()
