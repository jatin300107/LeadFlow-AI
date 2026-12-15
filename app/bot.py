from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass

from app.config import Settings
from app.crm import Lead
from app.exceptions import LLMError
from app.intents import Intent
from app.providers import LLMProvider
from app.stages import Stage

logger = logging.getLogger("whyco.bot")

MAX_REPLY_CHARS = 1500

# Edit the first line to match the business in the assessment brief.
SYSTEM_PROMPT = """You are the WhatsApp assistant for a small business that handles customer enquiries.
Rules:
- Reply in the same language the customer uses (English or Hinglish).
- Maximum 2 short sentences. Plain text only, no markdown, no lists.
- Ask at most one question per reply.
- Never invent prices, availability or policies. If unsure, say the team will confirm.
- Never say a booking is confirmed. Booking confirmations are sent separately by the system.
- Follow the stage goal you are given."""

STAGE_GOALS = {
    Stage.NEW: "Greet warmly and ask what they are looking for.",
    Stage.ENGAGED: "Answer their question helpfully, then invite them to reply 'book' to arrange a call.",
    Stage.BOOKED: "The customer is already booked. Answer briefly and ask if they need anything else.",
}

FALLBACK_REPLIES = {
    Stage.NEW: "Hi! Thanks for reaching out. What are you looking for? I'll help you right away.",
    Stage.ENGAGED: "Thanks for the details. Would you like to book a call? Just reply 'book' and I'll set it up.",
    Stage.BOOKED: "You're already booked in. Is there anything else I can help you with?",
}

NON_TEXT_REPLY = "I can only read text messages right now. Could you type your question?"


@dataclass(frozen=True)
class Reply:
    text: str
    source: str                 # "llm", "template" or "fallback"
    provider: str | None = None
    latency_ms: int | None = None


def build_user_prompt(stage: Stage, first_message: str, last_reply: str | None, message: str) -> str:
    return (
        f"Stage goal: {STAGE_GOALS[stage]}\n"
        f"Customer's first message: {first_message}\n"
        f"Your previous reply: {last_reply or 'none'}\n"
        f"Customer's new message: {message}"
    )


def _booking_confirmation(message: str, booking_link: str) -> str:
    return (
        f'Done! Your booking request is confirmed. Noted: "{message[:100]}". '
        f"Pick or change your slot here: {booking_link}"
    )


async def generate_reply(
    provider: LLMProvider,
    settings: Settings,
    lead: Lead,
    message: str,
    new_stage: Stage,
    intent: Intent,
) -> Reply:
    # Booking and non-text replies are fixed templates so they never depend on the LLM.
    if intent is Intent.NON_TEXT:
        return Reply(NON_TEXT_REPLY, "template")
    if intent is Intent.BOOKING:
        return Reply(_booking_confirmation(message, settings.booking_link), "template")

    prompt = build_user_prompt(new_stage, lead.first_message, lead.last_reply, message)
    started = time.perf_counter()
    try:
        text = await asyncio.wait_for(
            provider.generate(SYSTEM_PROMPT, prompt),
            timeout=settings.llm_timeout_seconds,
        )
    except asyncio.TimeoutError:
        logger.warning("LLM timeout provider=%s after %.1fs", provider.name, settings.llm_timeout_seconds)
    except LLMError as exc:
        logger.warning("LLM failure provider=%s type=%s detail=%s", exc.provider, type(exc).__name__, exc)
    else:
        latency_ms = int((time.perf_counter() - started) * 1000)
        return Reply(text[:MAX_REPLY_CHARS], "llm", provider.name, latency_ms)

    return Reply(FALLBACK_REPLIES[new_stage], "fallback", provider.name, None)