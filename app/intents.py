from __future__ import annotations

import re
from enum import Enum


class Intent(str, Enum):
    GREETING = "greeting"
    INQUIRY = "inquiry"
    BOOKING = "booking"
    BOOKING_STATUS = "booking_status"
    NON_TEXT = "non_text"


_BOOKING_TOPIC_RE = re.compile(
    r"\b(book|booked|booking|schedule|appointment|call|callback|meeting|demo|slot|zoom|confirmed|confirmation|status)\b"
)
_BOOK_VERBS = {"book", "schedule"}
_CALL_WORDS = {"call", "callback", "meeting", "demo", "appointment"}
_ASKING_FOR_IT = {"me", "karo", "kardo", "chahiye", "chahta", "chahti"}
_QUESTION_WORDS = {
    "can", "could", "what", "how", "why", "when", "where", "does",
    "is", "are", "will", "would", "should", "which", "who", "kya", "kaise",
}
_NEGATIONS = {
    "no", "not", "dont", "don", "didnt", "didn", "wont", "won", "cant", "wouldnt",
    "cannot", "never", "nahi", "nahin", "cancel", "unbook", "later", "maybe", "stop",
}
_MAX_BOOKING_WORDS = 8

_LOW_SIGNAL = {
    "hi", "hii", "hiii", "hello", "hey", "hlo", "helo", "namaste", "नमस्ते",
    "ok", "okay", "k", "thanks", "thank", "you", "thx", "hmm",
}
_AFFIRMATIVE = {
    "yes", "yeah", "yep", "yup", "sure", "haan", "ha", "han",
    "ok", "okay", "please", "pls", "kar", "do", "kardo",
}


def _is_explicit_booking_request(tokens: list[str], raw: str) -> bool:
    words = set(tokens)
    if "?" in raw or len(tokens) > _MAX_BOOKING_WORDS:
        return False
    if words & _QUESTION_WORDS or words & _NEGATIONS:
        return False
    if words & _BOOK_VERBS:
        return True
    return bool(words & _CALL_WORDS) and bool(words & _ASKING_FOR_IT)


def classify_keywords(text: str, offered_booking: bool = False, already_booked: bool = False) -> Intent:
    """Conservative keyword fallback classifier."""
    text = (text or "").strip()
    if not text:
        return Intent.NON_TEXT

    normalized = text.lower().replace("'", "").replace("’", "")
    cleaned = re.sub(r"[^\w\s]", " ", normalized)
    tokens = cleaned.split()

    if already_booked and _BOOKING_TOPIC_RE.search(cleaned):
        return Intent.BOOKING_STATUS
    if _is_explicit_booking_request(tokens, text):
        return Intent.BOOKING
    if offered_booking and tokens and len(tokens) <= _MAX_BOOKING_WORDS and set(tokens) <= _AFFIRMATIVE:
        return Intent.BOOKING
    if not tokens or set(tokens) <= _LOW_SIGNAL:
        return Intent.GREETING
    return Intent.INQUIRY
