import os
import json
from .general import valid_email, valid_cell_no
from .sms_helper import SMS_PROVIDERS


class InvalidMessage(Exception):
    """
    The message can never succeed (bad JSON or missing fields).
    Retrying will not help, so it goes straight to the poison queue.
    """


def parse_message(content):
    try:
        data = json.loads(content)
    except (TypeError, ValueError) as e:
        raise InvalidMessage(f"Not valid JSON: {e}")
    if not isinstance(data, dict):
        raise InvalidMessage("Message body must be a JSON object")
    return data


def _require_text(data, key):
    val = data.get(key)
    if not isinstance(val, str) or not val.strip():
        raise InvalidMessage(f"Missing or empty field: {key}")
    return val


def validate_email_msg(data):
    to = _require_text(data, "to")
    for addr in to.split(","):
        if not valid_email(addr):
            raise InvalidMessage(f"Invalid e-mail address: {addr.strip()}")
    _require_text(data, "subject")
    _require_text(data, "body")
    for key in ["cc", "reply_to", "from"]:
        if data.get(key):
            for addr in str(data[key]).split(","):
                if not valid_email(addr):
                    raise InvalidMessage(f"Invalid {key} address: {addr.strip()}")
    return data


def validate_sms_msg(data):
    cell_no = _require_text(data, "cell_no")
    if not valid_cell_no(cell_no):
        raise InvalidMessage(f"Invalid cell number: {cell_no}")
    _require_text(data, "msg")
    data["provider"] = data.get("provider") or os.getenv("SMS_PROVIDER", "console")
    if data["provider"] not in SMS_PROVIDERS:
        raise InvalidMessage(f"Unknown SMS provider: {data['provider']}")
    return data
