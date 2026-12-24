from app.intents import Intent, classify_keywords
from app.stages import Stage, next_stage


def test_status_question_is_not_a_new_booking():
    assert classify_keywords("how do you know i am booked", already_booked=True) is Intent.BOOKING_STATUS
    assert classify_keywords("book a call", already_booked=True) is Intent.BOOKING_STATUS


def test_booking_status_never_changes_stage():
    assert next_stage(Stage.ENGAGED, Intent.BOOKING_STATUS, False) is Stage.ENGAGED


def test_fallback_does_not_book_on_questions_or_refusals():
    assert classify_keywords("okk can i book whenever i want to") is Intent.INQUIRY
    assert classify_keywords("no i dont want to book now") is Intent.INQUIRY
    assert classify_keywords("i didnt wanted to book but u did") is Intent.INQUIRY
    assert classify_keywords("what does sending book does") is Intent.INQUIRY
    assert classify_keywords("I wouldn't book now") is Intent.INQUIRY
    assert classify_keywords("I cannot book now") is Intent.INQUIRY
    assert classify_keywords("please book a call with me now tomorrow next week") is Intent.INQUIRY
    assert classify_keywords("yes yes yes yes yes yes yes yes yes", offered_booking=True) is Intent.INQUIRY


def test_fallback_still_books_on_direct_requests():
    assert classify_keywords("book") is Intent.BOOKING
    assert classify_keywords("yeahh book") is Intent.BOOKING
    assert classify_keywords("please book a call") is Intent.BOOKING
    assert classify_keywords("kal call karo") is Intent.BOOKING


def test_cancel_moves_booked_back_to_engaged():
    assert next_stage(Stage.BOOKED, Intent.CANCEL, False) is Stage.ENGAGED


def test_cancel_without_a_booking_changes_nothing():
    assert next_stage(Stage.ENGAGED, Intent.CANCEL, False) is Stage.ENGAGED
    assert next_stage(Stage.NEW, Intent.CANCEL, False) is Stage.NEW


def test_can_rebook_after_cancel():
    assert next_stage(Stage.ENGAGED, Intent.BOOKING, False) is Stage.BOOKED


def test_keyword_cancel_rules():
    assert classify_keywords("cancel it", already_booked=True) is Intent.CANCEL
    assert classify_keywords("no unbook me i dont want booking rn", already_booked=True) is Intent.CANCEL
    assert classify_keywords("dont cancel", already_booked=True) is Intent.INQUIRY
    assert classify_keywords("can't cancel", already_booked=True) is Intent.INQUIRY
    assert classify_keywords("can i cancel?", already_booked=True) is Intent.INQUIRY
    assert classify_keywords("cancel", already_booked=False) is Intent.INQUIRY
