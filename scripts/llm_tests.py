"""Compare Claude and Gemini latency with the production prompt.

Run from the project root: python -m scripts.benchmark_llm
"""
from __future__ import annotations

import asyncio
import statistics
import time

from app.bot import SYSTEM_PROMPT, build_user_prompt
from app.config import get_settings
from app.crm import Lead
from app.exceptions import LLMError
from app.providers import LLMProvider, build_provider
from app.stages import Stage

MESSAGES = [
    "what services do you offer",
    "how much does it cost",
    "i need this for my small shop",
    "can you tell me more about the process",
    "do you work on weekends",
    "mera budget kam hai, koi option hai?",
    "how long does it take",
    "is there any discount",
    "what details do you need from me",
    "i am not sure yet",
    "can i get it done this week",
    "who will handle my work",
]
ROUNDS = 2


async def bench(provider: LLMProvider, timeout: float) -> None:
    lead = Lead("0", Stage.ENGAGED, "hi", "hi", None, None)
    prompts = [build_user_prompt(lead, m, "https://example.com") for m in MESSAGES] * ROUNDS
    await provider.generate(SYSTEM_PROMPT, prompts[0], json_output=True)

    times_ms: list[float] = []
    failures = 0
    for prompt in prompts:
        started = time.perf_counter()
        try:
            await asyncio.wait_for(
                provider.generate(SYSTEM_PROMPT, prompt, json_output=True),
                timeout=timeout,
            )
        except (LLMError, asyncio.TimeoutError) as exc:
            failures += 1
            print(f"  [{provider.name}] failure: {type(exc).__name__}: {exc}")
            continue
        times_ms.append((time.perf_counter() - started) * 1000)

    if not times_ms:
        print(f"{provider.name}: all {failures} calls failed")
        return
    times_ms.sort()
    p95 = times_ms[min(len(times_ms) - 1, int(len(times_ms) * 0.95))]
    print(
        f"{provider.name}: n={len(times_ms)} failures={failures} "
        f"min={times_ms[0]:.0f}ms median={statistics.median(times_ms):.0f}ms "
        f"mean={statistics.mean(times_ms):.0f}ms p95={p95:.0f}ms"
    )


async def main() -> None:
    settings = get_settings()
    for name in ("claude", "gemini"):
        try:
            provider = build_provider(name, settings)
        except Exception as exc:
            print(f"Skipping {name}: {exc}")
            continue
        await bench(provider, settings.llm_timeout_seconds)


if __name__ == "__main__":
    asyncio.run(main())