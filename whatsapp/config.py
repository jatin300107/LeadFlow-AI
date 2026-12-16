'''"""Application configuration."""
from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache

from dotenv import load_dotenv

from app.exceptions import ConfigError

load_dotenv()


@dataclass(frozen=True)
class Settings:
    validate_signature: bool
    meta_verify_token: str
    meta_app_secret: str
    meta_access_token: str
    meta_phone_number_id: str
    graph_api_version: str
    supabase_url: str
    supabase_key: str
    llm_provider: str
    llm_timeout_seconds: float
    anthropic_api_key: str
    claude_model: str
    gemini_api_key: str
    gemini_model: str
    booking_link: str


def _require(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise ConfigError(f"Missing environment variable: {name}")
    return value


def _env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    return raw.strip().lower() in {"1", "true", "yes"}


def _env_float(name: str, default: float) -> float:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        value = float(raw)
    except ValueError as exc:
        raise ConfigError(f"{name} must be a number, got {raw!r}") from exc
    if value <= 0:
        raise ConfigError(f"{name} must be greater than 0")
    return value


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    validate = _env_bool("VALIDATE_SIGNATURE", True)
    provider = os.getenv("LLM_PROVIDER", "claude").strip().lower()
    if provider not in {"claude", "gemini"}:
        raise ConfigError(f"LLM_PROVIDER must be 'claude' or 'gemini', got {provider!r}")

    settings = Settings(
        validate_signature=validate,
        meta_verify_token=_require("META_VERIFY_TOKEN"),
        meta_app_secret=_require("META_APP_SECRET","") if validate else os.getenv("META_APP_SECRET", ""),
        meta_access_token=_require("META_ACCESS_TOKEN",""),
        meta_phone_number_id=_require("META_PHONE_NUMBER_ID",""),
        telegram_bot_token = os.getenv("TELEGRAM_BOT_TOKEN "),
        telegram_app_secret = os.getenv("TELEGRAM_WEBHOOK_SECRET")
        graph_api_version=os.getenv("GRAPH_API_VERSION", "v23.0").strip(),
        supabase_url=_require("SUPABASE_URL"),
        supabase_key=_require("SUPABASE_KEY"),
        llm_provider=provider,
        llm_timeout_seconds=_env_float("LLM_TIMEOUT_SECONDS", 8.0),
        anthropic_api_key=os.getenv("ANTHROPIC_API_KEY", "").strip(),
        claude_model=os.getenv("CLAUDE_MODEL", "claude-haiku-5-5").strip(),
        gemini_api_key=os.getenv("GEMINI_API_KEY", "").strip(),
        gemini_model=os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip(),
        booking_link=_require("BOOKING_LINK"),
    )

    selected_key = settings.anthropic_api_key if provider == "claude" else settings.gemini_api_key
    if not selected_key:
        raise ConfigError(f"LLM_PROVIDER={provider} but its API key is not set")
    return settings '''