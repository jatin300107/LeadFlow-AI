from __future__ import annotations

import re
from enum import Enum


class Intent(str, Enum):
    GREETING = "greeting"    # hi, ok, thanks: no real content
    INQUIRY = "inquiry"      # real message with content
    BOOKING = "booking"      # wants a call, meeting, appointment
    NON_TEXT = "non_text"    # image, voice note, empty body


# Tune these lists to the business in the assessment brief.
_BOOKING_RE = re.compile(
    r"\b(book|booking|booked|schedule|appointment|call|callback|meeting|meet|demo|visit|slot|zoom)\b"
    r"|baat karni|baat karna|milna|milte"
)

_LOW_SIGNAL = {
    "hi", "hii", "hiii", "hello", "hey", "hlo", "helo", "namaste", "नमस्ते",
    "ok", "okay", "k", "thanks", "thank", "you", "thx", "hmm",
}

_AFFIRMATIVE = {
    "yes", "yeah", "yep", "yup", "sure", "haan", "ha", "han",
    "ok", "okay", "please", "pls", "kar", "do", "kardo",
}


def classify(text: str, offered_booking: bool = False) -> Intent:
    """Classify one incoming message.

    offered_booking is True when our previous reply invited the person to book,
    so a bare "yes" counts as a booking request.
    """
    text = (text or "").strip()
    if not text:
        return Intent.NON_TEXT

    cleaned = re.sub(r"[^\w\s]", " ", text.lower())
    tokens = cleaned.split()

    if _BOOKING_RE.search(cleaned):
        return Intent.BOOKING
    if offered_booking and tokens and set(tokens) <= _AFFIRMATIVE:
        return Intent.BOOKING
    if not tokens or set(tokens) <= _LOW_SIGNAL:
        return Intent.GREETING
    return Intent.INQUIRY