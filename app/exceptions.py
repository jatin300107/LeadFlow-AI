class BotError(Exception):
    """Base class for every error this app raises on purpose."""


class ConfigError(BotError):
    """Missing or invalid configuration. Raised at startup."""


class InvalidStageError(BotError):
    """A stage value from the database is not one we know."""


# Webhook / Twilio
class WebhookError(BotError):
    """Base class for problems with the incoming request."""


class WebhookValidationError(WebhookError):
    """Request did not come from Twilio (bad or missing signature)."""


class InvalidPayloadError(WebhookError):
    """Request is missing fields we need."""


# CRM
class CRMError(BotError):
    """Any failure talking to the CRM database."""


class LeadNotFoundError(CRMError):
    """Tried to update a lead that does not exist."""


# LLM providers
class LLMError(BotError):
    """Base class for LLM failures. Always carries the provider name."""

    def __init__(self, message: str, provider: str = "unknown") -> None:
        super().__init__(message)
        self.provider = provider


class LLMTimeoutError(LLMError):
    """Provider did not answer in time."""


class LLMRateLimitError(LLMError):
    """Provider rejected the call because of rate limits or quota."""


class LLMProviderError(LLMError):
    """Provider returned an API or network error."""


class LLMEmptyResponseError(LLMError):
    """Provider answered but produced no usable text."""


class LLMBadOutputError(LLMError):
    """Provider answered, but not in the JSON shape we asked for."""


class MessageSendError(BotError):
    """Failed to send a message to the user."""


class BookingError(BotError):
    """Booking details are missing """

class MissingDateTime(BookingError):
    """Booking details are missing date or time"""