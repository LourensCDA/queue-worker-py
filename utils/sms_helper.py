import os
import uuid
import logging
import requests

# Every provider has the same shape:
#   providerSend(msg, dest) -> {"msg_id": "..."} on success, None on failure
# A real gateway (SMSPortal, BulkSMS, ...) plugs in the same way: write one
# function that calls its API and add it to SMS_PROVIDERS.


# console provider: logs the SMS instead of sending it (default for local runs)
def consoleSend(msg, dest):
    msg_id = f"console-{uuid.uuid4()}"
    logging.info(f"[console sms] to={dest} id={msg_id} msg={msg}")
    return {"msg_id": msg_id}


# generic HTTP provider: POST JSON with a bearer token
def httpSend(msg, dest):
    url = os.getenv("SMS_HTTP_URL")
    if not url:
        logging.error("SMS_HTTP_URL is not set")
        return None

    try:
        sendResponse = requests.post(
            url,
            headers={"Authorization": f"Bearer {os.getenv('SMS_HTTP_TOKEN', '')}"},
            json={"to": dest, "body": msg},
            timeout=30,
        )

        if sendResponse.status_code in [200, 201, 202]:
            logging.debug(f"Success: {sendResponse.text}")
            body = sendResponse.json() if sendResponse.content else {}
            return {"msg_id": str(body.get("id", ""))}
        else:
            logging.error(f"Error {sendResponse.status_code}: {sendResponse.text}")
    except Exception as e:
        logging.error(f"Error: {e}")

    return None


SMS_PROVIDERS = {
    "console": consoleSend,
    "http": httpSend,
}
