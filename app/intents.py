from __future__ import annotations

import re
from enum import Enum


class Intent(str, Enum):
    GREETING = "greeting"
    INQUIRY = "inquiry"
    BOOKING = "booking"
    BOOKING_STATUS = "booking_status"
    NON_TEXT = "non_text"


# Tune these lists to the business in the assessment brief.
_BOOKING_RE = re.compile(
    r"\b(book|schedule|appointment|call|callback|meeting|meet|demo|visit|slot|zoom)\b"
    r"|baat karni|baat karna|milna|milte"
)
_STATUS_RE = re.compile(r"\b(booked|booking|confirmed|confirmation|status)\b")

_LOW_SIGNAL = {
    "hi", "hii", "hiii", "hello", "hey", "hlo", "helo", "namaste", "नमस्ते",
    "ok", "okay", "k", "thanks", "thank", "you", "thx", "hmm",
}

_AFFIRMATIVE = {
    "yes", "yeah", "yep", "yup", "sure", "haan", "ha", "han",
    "ok", "okay", "please", "pls", "kar", "do", "kardo",
}


def classify_keywords(text: str, offered_booking: bool = False, already_booked: bool = False) -> Intent:
    """Conservative keyword fallback classifier."""
    text = (text or "").strip()
    if not text:
        return Intent.NON_TEXT
    cleaned = re.sub(r"[^\w\s]", " ", text.lower())
    tokens = cleaned.split()
    wants_booking = bool(_BOOKING_RE.search(cleaned))
    asks_status = bool(_STATUS_RE.search(cleaned))
    if already_booked and (wants_booking or asks_status):
        return Intent.BOOKING_STATUS
    if wants_booking:
        return Intent.BOOKING
    if offered_booking and tokens and set(tokens) <= _AFFIRMATIVE:
        return Intent.BOOKING
    if not tokens or set(tokens) <= _LOW_SIGNAL:
        return Intent.GREETING
    return Intent.INQUIRY