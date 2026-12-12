import logging
import utils

CHANNEL = "sms"
validate = utils.validate_sms_msg


# @desc send one SMS through the provider named in the message
# @return dict with recipient/provider details on success, None on failure
def handle(data):
    send = utils.SMS_PROVIDERS[data["provider"]]
    logging.debug(f"Sending SMS to {data['cell_no']} via {data['provider']}")

    response = send(data["msg"], data["cell_no"])
    if not response:
        return None

    return {
        "recipient": data["cell_no"],
        "provider": data["provider"],
        "provider_msg_id": response.get("msg_id"),
    }
