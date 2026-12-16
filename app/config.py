from __future__ import annotations

import os
import re
from dataclasses import dataclass
from functools import lru_cache

from dotenv import load_dotenv

from app.exceptions import ConfigError

load_dotenv()

_SECRET_RE = re.compile(r"^[A-Za-z0-9_-]{1,256}$")


@dataclass(frozen=True)
class Settings:
    telegram_bot_token: str
    telegram_webhook_secret: str
    supabase_url: str
    supabase_key: str
    llm_provider: str
    llm_timeout_seconds: float
    anthropic_api_key: str
    claude_model: str
    gemini_api_key: str
    gemini_model: str
    gemini_fallback_model: str
    booking_link: str


def _require(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise ConfigError(f"Missing environment variable: {name}")
    return value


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
    provider = os.getenv("LLM_PROVIDER", "gemini").strip().lower()
    if provider not in {"claude", "gemini"}:
        raise ConfigError(f"LLM_PROVIDER must be 'claude' or 'gemini', got {provider!r}")

    secret = _require("TELEGRAM_WEBHOOK_SECRET")
    if not _SECRET_RE.match(secret):
        raise ConfigError("TELEGRAM_WEBHOOK_SECRET may only contain A-Z, a-z, 0-9, _ and -")

    settings = Settings(
        telegram_bot_token=_require("TELEGRAM_BOT_TOKEN"),
        telegram_webhook_secret=secret,
        supabase_url=_require("SUPABASE_URL"),
        supabase_key=_require("SUPABASE_KEY"),
        llm_provider=provider,
        llm_timeout_seconds=_env_float("LLM_TIMEOUT_SECONDS", 8.0),
        anthropic_api_key=os.getenv("ANTHROPIC_API_KEY", "").strip(),
        claude_model=os.getenv("CLAUDE_MODEL", "claude-haiku-5-5").strip(),
        gemini_api_key=os.getenv("GEMINI_API_KEY", "").strip(),
        gemini_model=os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip(),
        gemini_fallback_model=os.getenv("GEMINI_FALLBACK_MODEL", "").strip(),
        booking_link=_require("BOOKING_LINK"),
    )

    selected_key = settings.anthropic_api_key if provider == "claude" else settings.gemini_api_key
    if not selected_key:
        raise ConfigError(f"LLM_PROVIDER={provider} but its API key is not set")
    return settings