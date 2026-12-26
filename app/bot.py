from __future__ import annotations
from datetime import datetime
import asyncio
import json
import logging
import re
import time
from dataclasses import dataclass

from app.config import Settings
from app.crm import Lead
from app.exceptions import LLMBadOutputError, LLMError , BookingError , MissingDateTime
from app.intents import Intent, classify_keywords
from app.providers import LLMProvider
from app.stages import Stage

logger = logging.getLogger("whyco.bot")

MAX_REPLY_CHARS = 1500

# Edit the first line to match the business in the assessment brief.
SYSTEM_PROMPT = f"""You are the chat assistant for a small business that handles customer enquiries.
Answer every customer message with ONE JSON object and nothing else:
{{"intent": "<greeting|inquiry|booking|booking_status|cancel|reschedule>", "reply": "<your reply>","booking_details": {{"scheduled_at": "<date and time of the booking/rescheduling request>"}}}}.

Intent rules:
- booking: the customer clearly asks for, or agrees to, a call, meeting or appointment now. A short "yes" or "ok" right after you offered a call counts.
- cancel: the customer clearly asks to cancel or undo an existing booking now ("cancel it", "unbook me"). Set reply to an empty string: the system sends the cancellation message itself.
- booking_status: the customer asks about a booking they already made, wants to change or reschedule it, or complains about it, without clearly asking to cancel.
- reschedule: the customer wants to change the time or date of an existing booking.
- inquiry: everything else with real content, including questions about you, complaints about your replies, "maybe later", declining a call, and questions about whether they CAN book.
- greeting: only a greeting, thanks or similar with no content.
- The word "book" alone does not make it booking. Questions about booking ("can I book", "what does book do") and refusals are inquiry. Questions about an existing booking are booking_status, never booking. 
- special reply format on rescheduling and booking intent return with booking details feild too.
- booking details must contain the timing and date of the booking or rescheduling request. If the customer does not specify a time, you can say "customer wants to book/reschedule a call, but did not specify a time".
Reply rules:
- Same language as the customer (English or Hinglish). Maximum 2 short sentences. Plain text, at most one question.
- Never invent prices, availability or policies. If unsure, say you are not sure.
- Never promise that the team will follow up, call, email or look into anything. You cannot do that.
- If the customer only greeted, ask what they are looking for.
- If they have said what they need and you have not offered a call yet, end by inviting them to reply 'book'.
- For booking_status, answer using the booking facts you are given. If they want to change the time, tell them they can pick a new slot from the booking link. If they say they did not want the booking, apologise briefly and tell them to reply 'cancel' to cancel it.
- If there is no booking, say so and offer to arrange a call.
- For booking, set reply to an empty string: the system sends the confirmation itself.
- Never say yourself that a booking is confirmed or scheduled.
Booking  and reschedulling rules:
- If the customer asks to book or reschedule, you must include the booking_details field in your JSON output. If they do not specify a proper date and time ask for them in the reply and leave the booking details empty if u dont have both the time and date u should get both date and time from user.
- If the customer asks to cancel, you must set the reply field to an empty string and leave the booking_details field empty. The system will send the cancellation message itself.
- The timings sent by the user should be ahead of current : {datetime.now().strftime('%Y-%m-%d %H:%M:%S')} and in the future. If the user sends a past timing, you must ask them to send a future timing in your reply and leave the booking_details field empty.

"""
FALLBACK_REPLIES = {
    Stage.NEW: "Hi! Thanks for reaching out. What are you looking for? I'll help you right away.",
    Stage.ENGAGED: "Sorry, I'm having trouble answering right now. Please try again in a moment, or reply 'book' to arrange a call.",
    Stage.BOOKED: "Sorry, I'm having trouble answering right now. Please try again in a moment.",
}

NON_TEXT_REPLY = "I can only read text messages right now. Could you type your question?"

CANCEL_REPLY = (
    "Done, your request is cancelled. If you picked a time slot, please also cancel it "
    "from your Calendly confirmation email. Message me any time to arrange a call again."
)
@dataclass(frozen=True)
class Reply:
    text: str
    source: str
@dataclass(frozen=True)
class Booking_Details:
    scheduled_at: datetime

@dataclass(frozen=True)
class Analysis:
    intent: Intent
    llm_text: str | None
    intent_source: str
    provider: str | None = None
    latency_ms: int | None = None
    booking_details: Booking_Details | None = None


_INVALID_BOOKING_TIMING_REPLY = (
    "The timing you provided is in the past. Please provide a future date and time for booking/rescheduling."
)

_ALLOWED_LLM_INTENTS = {
    Intent.GREETING, Intent.INQUIRY, Intent.BOOKING, Intent.BOOKING_STATUS, Intent.CANCEL, Intent.RESCHEDULE
}


def build_user_prompt(lead: Lead, message: str, booking_link: str) -> str:
    if lead.stage is Stage.BOOKED:
        facts = (
            f"Customer is already booked. Booking note: {lead.booking_details or 'none'}. "
            f"Booking link: {booking_link}"
        )
    else:
        facts = "Customer has no booking yet."
    return (
        f"Booking facts: {facts}\n"
        f"Customer's first message: {lead.first_message}\n"
        f"Your previous reply: {lead.last_reply or 'none'}\n"
        f"Customer's new message: {message}"
    )


def parse_llm_output(raw: str, provider_name: str) -> tuple[Intent, str]:
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw.strip())
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end <= start:
        raise LLMBadOutputError("No JSON object in model output", provider_name)
    try:
        data = json.loads(text[start:end + 1])
    except json.JSONDecodeError as exc:
        raise LLMBadOutputError(f"Invalid JSON: {exc}", provider_name) from exc
    try:
        intent = Intent(str(data.get("intent", "")).strip().lower())
    except ValueError as exc:
        raise LLMBadOutputError(f"Unknown intent: {data.get('intent')!r}", provider_name) from exc
    if intent not in _ALLOWED_LLM_INTENTS:
        raise LLMBadOutputError(f"Intent not allowed from the model: {intent.value}", provider_name)
    reply = str(data.get("reply", "")).strip()
    if intent not in (Intent.BOOKING, Intent.CANCEL, Intent.RESCHEDULE) and not reply:
        raise LLMBadOutputError("Empty reply for a non-booking intent", provider_name)
    if intent in (Intent.BOOKING, Intent.RESCHEDULE):
        details = data.get("booking_details", {})
      
        scheduled_at=datetime.strptime(
                            details["scheduled_at"],
                            "%Y-%m-%d %H:%M:%S"
                        )
        
            
        booking_details = Booking_Details(

            scheduled_at=scheduled_at
        )

        if not booking_details and not reply:
            raise LLMBadOutputError("Empty booking_details for a booking/reschedule intent and no reply for it", provider_name)
    return intent, reply , booking_details if intent in (Intent.BOOKING, Intent.RESCHEDULE) else None



def _booking_confirmation(message: str, booking_link: str,booking_details: Booking_Details) -> str:
    return (
        f'Done! Your booking request is confirmed. Noted: "{booking_details.scheduled_at}". '
        f"Pick or change your slot here: {booking_link}"
    )

def _booking_reschedule_confirmation(message: str, booking_link: str,booking_details: Booking_Details) -> str:
    return (
        f'Done! Your rescheduling request is confirmed and your booking details are updated. Noted: "{booking_details.scheduled_at}". '
        f"Pick or change your slot here: {booking_link}"
    )

def _offered_booking(lead: Lead) -> bool:
    return "book" in (lead.last_reply or "").lower()


async def analyze(provider: LLMProvider, settings: Settings, lead: Lead, message: str) -> Analysis:
    if not message.strip():
        return Analysis(Intent.NON_TEXT, None, "rules")
    already_booked = lead.stage is Stage.BOOKED
    started = time.perf_counter()
    try:
        raw = await asyncio.wait_for(
            provider.generate(
                SYSTEM_PROMPT,
                build_user_prompt(lead, message, settings.booking_link),
                json_output=True,
            ),
            timeout=settings.llm_timeout_seconds,
        )
        print(raw)
        

        intent, text, booking_details = parse_llm_output(raw, provider.name)
       
        if intent in (Intent.BOOKING, Intent.RESCHEDULE) and not booking_details:
            raise BookingError("Booking details missing for booking/reschedule intent")
    except asyncio.TimeoutError:
        logger.warning("LLM timeout provider=%s after %.1fs", provider.name, settings.llm_timeout_seconds)
    except LLMError as exc:
        logger.warning("LLM failure provider=%s type=%s detail=%s", exc.provider, type(exc).__name__, exc)
    else:
        # Enforce state-dependent intent rules independently of model output.
        if intent is Intent.BOOKING and already_booked:
            intent = Intent.BOOKING_STATUS
        elif intent is Intent.CANCEL and not already_booked:
            intent = Intent.BOOKING_STATUS
        latency_ms = int((time.perf_counter() - started) * 1000)
        return Analysis(intent, text or None, "llm", provider.name, latency_ms,booking_details if intent in (Intent.BOOKING, Intent.RESCHEDULE) else None)
    intent = classify_keywords(
        message,
        offered_booking=_offered_booking(lead),
        already_booked=already_booked,
    )
    return Analysis(intent, None, "keywords", provider.name, None,booking_details)


def _booking_status_fallback(lead: Lead, booking_link: str) -> str:
    if lead.booking_details:
        return (
            f'Your booking request is on file: "{lead.booking_details[:100]}". '
            f"You can pick or change your slot here: {booking_link}"
        )
    return f"I don't see a booking for you yet. Reply 'book' and I'll arrange a call: {booking_link}"


def compose_reply(analysis: Analysis, settings: Settings, lead: Lead, new_stage: Stage, message: str) -> Reply:
    intent = analysis.intent
    if intent is Intent.NON_TEXT:
        return Reply(NON_TEXT_REPLY, "template")
    if intent is Intent.CANCEL:
        return Reply(CANCEL_REPLY, "template")
    if intent is Intent.BOOKING:
        if not analysis.booking_details:
            
            return Reply(analysis.llm_text, "llm")
            
        if analysis.booking_details.scheduled_at < datetime.now():
            return Reply(_INVALID_BOOKING_TIMING_REPLY, "template")
        
        return Reply(_booking_confirmation(message, settings.booking_link, analysis.booking_details), "template")
    if intent is Intent.RESCHEDULE:
        if not analysis.booking_details:
                    
                    return Reply(analysis.llm_text, "llm")
                    
        if analysis.booking_details.scheduled_at < datetime.now():
                    return Reply(_INVALID_BOOKING_TIMING_REPLY, "template")
        return Reply(_booking_reschedule_confirmation(message, settings.booking_link, analysis.booking_details), "template")
    if analysis.llm_text:
        return Reply(analysis.llm_text[:MAX_REPLY_CHARS], "llm")
    if intent is Intent.BOOKING_STATUS:
        return Reply(_booking_status_fallback(lead, settings.booking_link), "fallback")
    return Reply(FALLBACK_REPLIES[new_stage], "fallback")