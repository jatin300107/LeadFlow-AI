from app.channel import MAX_TEXT_CHARS, parse_update


def _message(message: dict) -> dict:
    return {
        "update_id": 1,
        "message": {
            "chat": {"id": 123, "type": "private"},
            "from": {"is_bot": False},
            **message,
        },
    }


def test_parse_update_truncates_long_text():
    result = parse_update(_message({"text": "x" * (MAX_TEXT_CHARS + 100)}))

    assert result is not None
    assert result.message_type == "text"
    assert len(result.body) == MAX_TEXT_CHARS


def test_parse_update_strips_control_characters():
    result = parse_update(_message({"text": "hel\x00lo\nwor\tld\x7f"}))

    assert result is not None
    assert result.body == "helloworld"


def test_parse_update_treats_control_only_text_as_non_text():
    result = parse_update(_message({"text": "\x00\x01\n\x7f"}))

    assert result is not None
    assert result.body == ""
    assert result.message_type == "other"
