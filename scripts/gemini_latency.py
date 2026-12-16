"""Call Gemini once and log the request latency.

Run from the project root with: python -m scripts.gemini_latency
"""
from __future__ import annotations

import asyncio
import logging
import os
import time

from dotenv import load_dotenv

from app.providers import GeminiProvider

REQUEST_TIMEOUT_SECONDS = 10.0
SYSTEM_PROMPT = "You are a concise assistant."
USER_PROMPT = "Reply with a short greeting."

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger("gemini_latency")


async def main() -> None:
    load_dotenv()
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise SystemExit("GEMINI_API_KEY is missing; set it in the environment or .env file.")

    model = os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip()
    provider = GeminiProvider(api_key, [model], REQUEST_TIMEOUT_SECONDS + 2)

    started = time.perf_counter()
    try:
        response = await asyncio.wait_for(
            provider.generate(SYSTEM_PROMPT, USER_PROMPT),
            timeout=REQUEST_TIMEOUT_SECONDS,
        )
    finally:
        latency_ms = (time.perf_counter() - started) * 1000
        logger.info("Gemini request latency: %.0f ms (model=%s)", latency_ms, model)

    print(response)


if __name__ == "__main__":
    asyncio.run(main())
