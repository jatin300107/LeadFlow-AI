from __future__ import annotations

import hmac
import unicodedata
from dataclasses import dataclass
from typing import Any

import httpx

from app.exceptions import InvalidPayloadError, MessageSendError, WebhookValidationError

SEND_TIMEOUT_SECONDS = 10.0
MAX_TEXT_CHARS = 4096
_MEDIA_KEYS = (
    "photo", "voice", "audio", "video", "video_note",
    "document", "sticker", "animation", "contact", "location",
)


@dataclass(frozen=True)
class IncomingMessage:
    contact_id: str     # Telegram chat id, used as the CRM key and as the reply target
    body: str           # empty for messages with no text or caption
    update_id: str      # unique per Telegram update, used for duplicate detection
    message_type: str   # text, photo, voice, ...


def validate_secret(header_value: str, expected: str) -> None:
    """Telegram echoes the secret we gave setWebhook in X-Telegram-Bot-Api-Secret-Token."""
    if not header_value or not hmac.compare_digest(header_value.encode(), expected.encode()):
        raise WebhookValidationError("Invalid or missing Telegram secret token")


def _clean_text(value: str) -> str:
    """Limit, sanitize, and trim user-provided text."""
    value = "".join(
        char for char in value
        if unicodedata.category(char) != "Cc"
    )
    return value[:MAX_TEXT_CHARS].strip()


def parse_update(payload: Any) -> IncomingMessage | None:
    """Return the user's message, or None for updates we deliberately ignore.

    Ignored: edits and other update types, group chats, and messages from bots.
    """
    if not isinstance(payload, dict):
        raise InvalidPayloadError("Update is not a JSON object")
    update_id = payload.get("update_id")
    if update_id is None:
        raise InvalidPayloadError("Update has no update_id")

    message = payload.get("message")
    if not isinstance(message, dict):
        return None

    chat = message.get("chat")
    if not isinstance(chat, dict) or "id" not in chat:
        raise InvalidPayloadError("Message has no chat id")
    if chat.get("type") != "private":
        return None

    sender = message.get("from")
    if isinstance(sender, dict) and sender.get("is_bot"):
        return None

    text = message.get("text")
    if isinstance(text, str):
        body = _clean_text(text)
        if body:
            message_type = "text"
            # Opening the bot sends "/start". Treat it as a plain greeting.
            if body == "/start" or body.startswith("/start "):
                body = "Hi"
        else:
            message_type = next((key for key in _MEDIA_KEYS if key in message), "other")
            caption = message.get("caption")
            body = _clean_text(caption) if isinstance(caption, str) else ""
    else:
        caption = message.get("caption")
        body = _clean_text(caption) if isinstance(caption, str) else ""
        message_type = next((key for key in _MEDIA_KEYS if key in message), "other")

    return IncomingMessage(
        contact_id=str(chat["id"]),
        body=body,
        update_id=str(update_id),
        message_type=message_type,
    )


def _error_description(response: httpx.Response) -> str:
    try:
        return str(response.json().get("description", ""))[:200]
    except (ValueError, AttributeError):
        return response.text[:200]


async def send_text(client: httpx.AsyncClient, *, chat_id: str, text: str, bot_token: str) -> None:
    url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
    try:
        response = await client.post(
            url, json={"chat_id": chat_id, "text": text}, timeout=SEND_TIMEOUT_SECONDS
        )
    except httpx.HTTPError as exc:
        # Never put str(exc) in the message: it can contain the URL, and the URL holds the bot token.
        raise MessageSendError(f"Telegram request failed: {type(exc).__name__}") from None
    if response.status_code != 200:
        raise MessageSendError(
            f"Telegram returned {response.status_code}: {_error_description(response)}"
        )