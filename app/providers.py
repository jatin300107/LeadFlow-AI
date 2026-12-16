from __future__ import annotations

from abc import ABC, abstractmethod

import anthropic
from google import genai
from google.genai import errors as genai_errors
from google.genai import types

from app.config import Settings
from app.exceptions import (
    ConfigError,
    LLMEmptyResponseError,
    LLMProviderError,
    LLMRateLimitError,
    LLMTimeoutError,
)

MAX_OUTPUT_TOKENS = 400


class LLMProvider(ABC):
    name: str

    @abstractmethod
    async def generate(self, system: str, user: str, json_output: bool = False) -> str:
        """Return the reply text or raise an LLMError subclass."""


class ClaudeProvider(LLMProvider):
    name = "claude"

    def __init__(self, api_key: str, model: str, timeout: float) -> None:
        # max_retries=0: the SDK's silent retries would hide real latency
        # and could push us past Twilio's webhook timeout.
        self._client = anthropic.AsyncAnthropic(api_key=api_key, timeout=timeout, max_retries=0)
        self._model = model

    async def generate(self, system: str, user: str, json_output: bool = False) -> str:
        try:
            response = await self._client.messages.create(
                model=self._model,
                max_tokens=MAX_OUTPUT_TOKENS,
                system=system,
                messages=[{"role": "user", "content": user}],
            )
        except anthropic.RateLimitError as exc:
            raise LLMRateLimitError(str(exc), self.name) from exc
        except anthropic.APITimeoutError as exc:
            raise LLMTimeoutError(str(exc), self.name) from exc
        except anthropic.APIError as exc:
            raise LLMProviderError(str(exc), self.name) from exc

        text = "".join(b.text for b in response.content if b.type == "text").strip()
        if not text:
            raise LLMEmptyResponseError("Claude returned no text", self.name)
        return text


class GeminiProvider(LLMProvider):
    name = "gemini"

    def __init__(self, api_key: str, model: str, timeout: float) -> None:
        self._client = genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(timeout=int(timeout * 1000)),  # milliseconds
        )
        self._model = model

    async def generate(self, system: str, user: str, json_output: bool = False) -> str:
        config = types.GenerateContentConfig(
            system_instruction=system,
            max_output_tokens=MAX_OUTPUT_TOKENS,
            temperature=0.4,
            # Thinking adds latency and can use up the token budget, leaving empty text.
            # If your chosen Gemini model rejects this setting, remove this line.
            thinking_config=types.ThinkingConfig(thinking_budget=0),
            response_mime_type="application/json" if json_output else None,
        )
        try:
            response = await self._client.aio.models.generate_content(
                model=self._model, contents=user, config=config
            )
        except genai_errors.APIError as exc:
            if exc.code == 429:
                raise LLMRateLimitError(str(exc), self.name) from exc
            raise LLMProviderError(str(exc), self.name) from exc

        text = (response.text or "").strip()
        if not text:
            raise LLMEmptyResponseError("Gemini returned no text", self.name)
        return text


def build_provider(name: str, settings: Settings) -> LLMProvider:
    # SDK timeout is slightly longer than the outer asyncio timeout in bot.py,
    # so the outer timeout is the one that decides.
    sdk_timeout = settings.llm_timeout_seconds + 2
    if name == "claude":
        if not settings.anthropic_api_key:
            raise ConfigError("ANTHROPIC_API_KEY is not set")
        return ClaudeProvider(settings.anthropic_api_key, settings.claude_model, sdk_timeout)
    if name == "gemini":
        if not settings.gemini_api_key:
            raise ConfigError("GEMINI_API_KEY is not set")
        return GeminiProvider(settings.gemini_api_key, settings.gemini_model, sdk_timeout)
    raise ConfigError(f"Unknown provider: {name!r}")