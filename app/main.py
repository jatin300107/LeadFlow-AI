from __future__ import annotations

import asyncio
import json
import logging
import time
from contextlib import asynccontextmanager

import httpx
from fastapi import BackgroundTasks, FastAPI, Request, Response

from app import bot, channel, crm
from app.config import Settings, get_settings
from app.exceptions import (
    BotError,
    InvalidPayloadError,
    MessageSendError,
    WebhookValidationError,
)
from app.intents import Intent
from app.providers import LLMProvider, build_provider
from app.stages import next_stage

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
# httpx logs full request URLs at INFO level, and Telegram's URL contains the bot token.
logging.getLogger("httpx").setLevel(logging.WARNING)
logger = logging.getLogger("whyco")

NON_TEXT_PLACEHOLDER = "[non-text message]"
GENERIC_ERROR_REPLY = "Sorry, something went wrong on our side. Please send your message again in a moment."


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()  # fail fast on bad configuration
    app.state.settings = settings
    app.state.provider = build_provider(settings.llm_provider, settings)
    app.state.http = httpx.AsyncClient()
    logger.info("Started. LLM provider=%s", settings.llm_provider)
    yield
    await app.state.http.aclose()


app = FastAPI(lifespan=lifespan)


@app.get("/health")
async def health() -> dict:
    return {"status": "ok"}


@app.post("/webhook")
async def receive_update(request: Request, background: BackgroundTasks) -> Response:
    settings: Settings = request.app.state.settings

    try:
        channel.validate_secret(
            request.headers.get("X-Telegram-Bot-Api-Secret-Token", ""),
            settings.telegram_webhook_secret,
        )
    except WebhookValidationError:
        logger.warning("Rejected request with invalid secret token")
        return Response(status_code=403)

    # The secret matched, so this really is Telegram. Telegram retries any non-200
    # answer, so a malformed update is logged and acknowledged instead of rejected.
    try:
        message = channel.parse_update(json.loads(await request.body() or b"{}"))
    except (InvalidPayloadError, json.JSONDecodeError) as exc:
        logger.warning("Ignoring malformed update: %s", exc)
        return Response(status_code=200)

    if message is not None:
        # Answer Telegram immediately. Slow LLM calls must not trigger retries.
        background.add_task(_process_message, request.app, message)
    return Response(status_code=200)


async def _process_message(app: FastAPI, message: channel.IncomingMessage) -> None:
    settings: Settings = app.state.settings
    try:
        reply_text = await _handle_message(app.state.provider, settings, message)
    except BotError as exc:
        logger.error("Handled bot error: %s: %s", type(exc).__name__, exc, exc_info=True)
        reply_text = GENERIC_ERROR_REPLY
    except Exception:
        logger.exception("Unexpected error while handling message")
        reply_text = GENERIC_ERROR_REPLY

    if not reply_text:
        return
    try:
        await channel.send_text(
            app.state.http,
            chat_id=message.contact_id,
            text=reply_text,
            bot_token=settings.telegram_bot_token,
        )
    except MessageSendError as exc:
        logger.error("Could not deliver reply to ***%s: %s", message.contact_id[-4:], exc)


async def _handle_message(
    provider: LLMProvider, settings: Settings, message: channel.IncomingMessage
) -> str | None:
    started = time.perf_counter()

    if not await asyncio.to_thread(crm.mark_message_processed, message.update_id):
        logger.info("Duplicate delivery ignored update_id=%s", message.update_id)
        return None

    stored_text = message.body or NON_TEXT_PLACEHOLDER
    lead, created = await asyncio.to_thread(crm.get_or_create_lead, message.contact_id, stored_text)

    analysis = await bot.analyze(provider, settings, lead, message.body)
    print(f"Analysis: intent={analysis.intent.value} source={analysis.intent_source} provider={analysis.provider} latency_ms={analysis.latency_ms} booking_details={analysis.booking_details}")
    new_stage = next_stage(lead.stage, analysis.intent, is_first_message=created)
    reply = bot.compose_reply(analysis, settings, lead, new_stage, message.body)

    await asyncio.to_thread(
        crm.update_lead,
        message.contact_id,
        new_stage,
        stored_text,
        reply.text,
        analysis.booking_details.scheduled_at if analysis.intent is Intent.BOOKING or analysis.intent is Intent.RESCHEDULE else None,
        analysis.intent is Intent.CANCEL,
    )

    logger.info(
        "contact=***%s stage=%s->%s intent=%s via=%s reply=%s provider=%s llm_ms=%s total_ms=%d",
        message.contact_id[-4:], lead.stage.value, new_stage.value, analysis.intent.value,
        analysis.intent_source, reply.source, analysis.provider, analysis.latency_ms,
        int((time.perf_counter() - started) * 1000),
    )
    return reply.text