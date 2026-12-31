from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from functools import lru_cache
from typing import Iterator
from datetime import datetime
import httpx
from postgrest.exceptions import APIError
from supabase import Client, create_client

from app.config import get_settings
from app.exceptions import ConfigError, CRMError, LeadNotFoundError
from app.stages import Stage, parse_stage

UNIQUE_VIOLATION = "23505"


@dataclass(frozen=True)
class Lead:
    contact_id: str
    stage: Stage
    first_message: str
    last_message: str
    last_reply: str | None
    booking_details: datetime | None

    @classmethod
    def from_row(cls, row: dict) -> "Lead":
        return cls(
            contact_id=row["contact_id"],
            stage=parse_stage(row["stage"]),
            first_message=row.get("first_message") or "",
            last_message=row.get("last_message") or "",
            last_reply=row.get("last_reply"),
            booking_details=row.get("booking_details"),
        )


@lru_cache(maxsize=1)
def _db() -> Client:
    settings = get_settings()
    try:
        return create_client(settings.supabase_url, settings.supabase_key)
    except Exception as exc:  # the SDK raises several types for a bad URL or key
        raise ConfigError(f"Could not create Supabase client: {exc}") from exc


@contextmanager
def _crm_errors(action: str) -> Iterator[None]:
    """Translate database and network errors into CRMError."""
    try:
        yield
    except (APIError, httpx.HTTPError, KeyError, IndexError) as exc:
        raise CRMError(f"CRM {action} failed: {exc}") from exc


def _find(contact_id: str) -> Lead | None:
    result = _db().table("leads").select("*").eq("contact_id", contact_id).limit(1).execute()
    return Lead.from_row(result.data[0]) if result.data else None


def mark_message_processed(message_sid: str) -> bool:
    """Return True the first time a MessageSid is seen, False for a duplicate delivery."""
    with _crm_errors("dedupe check"):
        try:
            _db().table("processed_messages").insert({"message_sid": message_sid}).execute()
        except APIError as exc:
            if exc.code == UNIQUE_VIOLATION:
                return False
            raise
    return True


def get_or_create_lead(contact_id: str, first_message: str) -> tuple[Lead, bool]:
    """Return (lead, created). The unique contact_id column prevents duplicate rows."""
    with _crm_errors("lead lookup"):
        existing = _find(contact_id)
        if existing:
            return existing, False
        try:
            result = (
                _db()
                .table("leads")
                .insert({
                    "contact_id": contact_id,
                    "stage": Stage.NEW.value,
                    "first_message": first_message,
                    "last_message": first_message,
                })
                .execute()
            )
            return Lead.from_row(result.data[0]), True
        except APIError as exc:
            if exc.code != UNIQUE_VIOLATION:
                raise
        # Two messages from a new number arrived at once and the other one won the insert.
        existing = _find(contact_id)
        if existing is None:
            raise CRMError("Lead missing right after a unique violation")
        return existing, False


def update_lead(
    contact_id: str,
    stage: Stage,
    last_message: str,
    last_reply: str,
    booking_details: datetime | None = None,
    clear_booking: bool = False,
) -> None:
    payload: dict[str, str | None] = {
        "stage": stage.value,
        "last_message": last_message,
        "last_reply": last_reply,
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }
    if clear_booking:
        payload["booking_details"] = None
    elif booking_details:
        payload["booking_details"] = str(booking_details)
    with _crm_errors("lead update"):
        result = _db().table("leads").update(payload).eq("contact_id", contact_id).execute()
        if not result.data:
            raise LeadNotFoundError(f"No lead found for contact_id ending {contact_id[-4:]}")