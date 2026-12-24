from __future__ import annotations

from enum import Enum

from app.exceptions import InvalidStageError
from app.intents import Intent


class Stage(str, Enum):
    NEW = "New"
    ENGAGED = "Engaged"
    BOOKED = "Booked"


_RANK = {Stage.NEW: 0, Stage.ENGAGED: 1, Stage.BOOKED: 2}


def parse_stage(value: str) -> Stage:
    try:
        return Stage(value)
    except ValueError as exc:
        raise InvalidStageError(f"Unknown stage value: {value!r}") from exc


def next_stage(current: Stage, intent: Intent, is_first_message: bool) -> Stage:
    """The only place stage rules live.

    - A booking request always moves the lead to Booked.
    - A real message moves New to Engaged, but never on the very first message.
    - Greetings, acknowledgements and non-text messages change nothing.
    - Cancellation moves Booked back to Engaged; other transitions never move backwards.
    """

    if intent is Intent.CANCEL:
        return Stage.ENGAGED if current is Stage.BOOKED else current
    if intent is Intent.BOOKING:
        target = Stage.BOOKED
    elif intent is Intent.INQUIRY and not is_first_message:
        target = Stage.ENGAGED
    else:
        target = current
    return target if _RANK[target] > _RANK[current] else current