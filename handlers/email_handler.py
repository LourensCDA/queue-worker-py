import os
import logging
import utils

CHANNEL = "email"
validate = utils.validate_email_msg


# @desc send one e-mail message.
# @return dict with recipient/provider details on success, None on failure
#         (None leaves the message on the queue so it is retried)
def handle(data):
    emailObj = utils.EmailMsg(
        to=data["to"],
        subject=data["subject"],
        body=data["body"],
        from_=data.get("from") or os.getenv("FROM_EMAIL", "noreply@example.com"),
        cc=data.get("cc"),
        reply_to=data.get("reply_to"),
    )

    email = utils.email_connect_env()
    if not email:
        return None

    try:
        logging.debug(f"Sending e-mail to {emailObj.to}")
        if not utils.email_send(email, emailObj):
            return None
    finally:
        utils.email_close(email)

    return {
        "recipient": emailObj.to,
        "provider": "smtp",
        "provider_msg_id": None,
    }
