"""Channel integrations."""
from __future__ import annotations

import hashlib
import hmac
from dataclasses import dataclass
from typing import Any

import httpx

from app.exceptions import InvalidPayloadError, MessageSendError, WebhookValidationError

SEND_TIMEOUT_SECONDS = 10.0


@dataclass(frozen=True)
class IncomingMessage:
    phone: str          # stored as +<country code><number>
    body: str           # empty for non-text messages
    message_id: str     # Meta's wamid, used for duplicate detection
    message_type: str   # text, image, audio, ...


def verify_subscription(mode: str | None, token: str | None, challenge: str | None, expected_token: str) -> str:
    """Answer Meta's one-time webhook handshake (the GET request)."""
    if mode != "subscribe" or not hmac.compare_digest(token or "", expected_token):
        raise WebhookValidationError("Webhook verification failed")
    return challenge or ""


def validate_signature(raw_body: bytes, signature_header: str, app_secret: str) -> None:
    """Check X-Hub-Signature-256: HMAC-SHA256 of the raw body, keyed with the app secret."""
    expected = "sha256=" + hmac.new(app_secret.encode(), raw_body, hashlib.sha256).hexdigest()
    if not signature_header or not hmac.compare_digest(expected, signature_header):
        raise WebhookValidationError("Invalid or missing X-Hub-Signature-256")


def parse_incoming(payload: Any) -> list[IncomingMessage]:
    """Extract user messages. Delivery-status callbacks contain none, so they give an empty list."""
    if not isinstance(payload, dict):
        raise InvalidPayloadError("Payload is not a JSON object")

    messages: list[IncomingMessage] = []
    try:
        for entry in payload.get("entry") or []:
            for change in entry.get("changes") or []:
                value = change.get("value") or {}
                for raw in value.get("messages") or []:
                    sender = str(raw.get("from", "")).strip()
                    message_id = str(raw.get("id", "")).strip()
                    if not sender or not message_id:
                        raise InvalidPayloadError("Message is missing 'from' or 'id'")
                    message_type = str(raw.get("type", "unknown"))
                    body = ""
                    if message_type == "text":
                        body = str((raw.get("text") or {}).get("body", "")).strip()
                    messages.append(
                        IncomingMessage(
                            phone="+" + sender.lstrip("+"),
                            body=body,
                            message_id=message_id,
                            message_type=message_type,
                        )
                    )
    except (AttributeError, TypeError) as exc:
        raise InvalidPayloadError(f"Unexpected payload shape: {exc}") from exc
    return messages


async def send_text(
    client: httpx.AsyncClient,
    *,
    to: str,
    text: str,
    phone_number_id: str,
    access_token: str,
    api_version: str,
) -> None:
    url = f"https://graph.facebook.com/{api_version}/{phone_number_id}/messages"
    payload = {
        "messaging_product": "whatsapp",
        "recipient_type": "individual",
        "to": to.lstrip("+"),
        "type": "text",
        "text": {"body": text, "preview_url": True},
    }
    try:
        response = await client.post(
            url,
            json=payload,
            headers={"Authorization": f"Bearer {access_token}"},
            timeout=SEND_TIMEOUT_SECONDS,
        )
        response.raise_for_status()
    except httpx.HTTPStatusError as exc:
        raise MessageSendError(
            f"WhatsApp API returned {exc.response.status_code}: {exc.response.text[:300]}"
        ) from exc
    except httpx.HTTPError as exc:
        raise MessageSendError(f"WhatsApp API request failed: {exc}") from exc