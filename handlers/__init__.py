import os
from . import email_handler, sms_handler

# channel name -> handler module (needs .validate(data) and .handle(data))
HANDLERS = {
    email_handler.CHANNEL: email_handler,
    sms_handler.CHANNEL: sms_handler,
}


def get_handler(channel):
    if channel not in HANDLERS:
        raise KeyError(f"No handler for channel: {channel}")
    return HANDLERS[channel]


# @desc which queue feeds which channel, from the environment
def get_channels():
    return [
        {"channel": "email", "queue": os.getenv("EMAIL_QUEUE", "emails")},
        {"channel": "sms", "queue": os.getenv("SMS_QUEUE", "sms")},
    ]

