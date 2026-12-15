from __future__ import annotations

import asyncio
import json
import logging
import time
from contextlib import asynccontextmanager

import httpx
from fastapi import BackgroundTasks, FastAPI, Request, Response
from fastapi.responses import PlainTextResponse

from app import channel, crm
from app.bot import generate_reply
from app.config import Settings, get_settings
from app.exceptions import (
    BotError,
    InvalidPayloadError,
    MessageSendError,
    WebhookValidationError,
)
from app.intents import Intent, classify
from app.providers import LLMProvider, build_provider
from app.stages import next_stage

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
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


@app.get("/webhook")
async def verify_webhook(request: Request) -> Response:
    """Meta calls this once when you save the webhook in its dashboard."""
    settings: Settings = request.app.state.settings
    params = request.query_params
    try:
        challenge = channel.verify_subscription(
            params.get("hub.mode"),
            params.get("hub.verify_token"),
            params.get("hub.challenge"),
            settings.meta_verify_token,
        )
    except WebhookValidationError as exc:
        logger.warning("Webhook verification rejected: %s", exc)
        return Response(status_code=403)
    return PlainTextResponse(challenge)


@app.post("/webhook")
async def receive_webhook(request: Request, background: BackgroundTasks) -> Response:
    settings: Settings = request.app.state.settings
    raw_body = await request.body()  # the signature is computed over these exact bytes

    try:
        if settings.validate_signature:
            channel.validate_signature(
                raw_body,
                request.headers.get("X-Hub-Signature-256", ""),
                settings.meta_app_secret,
            )
        messages = channel.parse_incoming(json.loads(raw_body or b"{}"))
    except WebhookValidationError:
        logger.warning("Rejected request with invalid signature")
        return Response(status_code=403)
    except (InvalidPayloadError, json.JSONDecodeError) as exc:
        logger.warning("Rejected bad payload: %s", exc)
        return Response(status_code=400)

    # Answer Meta immediately. Slow LLM calls must not make Meta retry the webhook.
    for message in messages:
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
            to=message.phone,
            text=reply_text,
            phone_number_id=settings.meta_phone_number_id,
            access_token=settings.meta_access_token,
            api_version=settings.graph_api_version,
        )
    except MessageSendError as exc:
        logger.error("Could not deliver reply to ***%s: %s", message.phone[-4:], exc)


async def _handle_message(
    provider: LLMProvider, settings: Settings, message: channel.IncomingMessage
) -> str | None:
    started = time.perf_counter()

    if not await asyncio.to_thread(crm.mark_message_processed, message.message_id):
        logger.info("Duplicate delivery ignored id=%s", message.message_id)
        return None

    stored_text = message.body or NON_TEXT_PLACEHOLDER
    lead, created = await asyncio.to_thread(crm.get_or_create_lead, message.phone, stored_text)

    offered_booking = "book" in (lead.last_reply or "").lower()
    intent = classify(message.body, offered_booking=offered_booking)
    new_stage = next_stage(lead.stage, intent, is_first_message=created)

    reply = await generate_reply(provider, settings, lead, message.body, new_stage, intent)

    await asyncio.to_thread(
        crm.update_lead,
        message.phone,
        new_stage,
        stored_text,
        reply.text,
        message.body if intent is Intent.BOOKING else None,
    )

    logger.info(
        "phone=***%s stage=%s->%s intent=%s source=%s provider=%s llm_ms=%s total_ms=%d",
        message.phone[-4:], lead.stage.value, new_stage.value, intent.value,
        reply.source, reply.provider, reply.latency_ms,
        int((time.perf_counter() - started) * 1000),
    )
    return reply.text