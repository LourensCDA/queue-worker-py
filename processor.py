import os
import logging
import utils
import handlers
import controllers

# outcomes of process_message
SENT = "sent"
DUPLICATE = "duplicate"
RETRY = "retry"
POISON = "poison"


def get_max_dequeue():
    return int(os.getenv("MAX_DEQUEUE", "5"))


# @desc decide if a message has failed too many times.
#       dequeue_count goes up by one every time the message is received, so
#       with MAX_DEQUEUE=5 a message gets 5 attempts and the 6th receive
#       moves it to the poison queue.
def should_poison(msg, max_dequeue=None):
    if max_dequeue is None:
        max_dequeue = get_max_dequeue()
    return (msg.dequeue_count or 0) > max_dequeue


def message_key(data, msg):
    """
    Idempotency key. The producer's own id is preferred (it survives the
    producer re-sending the same message). The queue message id is a
    fallback: it stays the same across redeliveries of one queue message.
    """
    return str(data.get("id") or msg.id)


def notify_support(subject, body):
    support = os.getenv("SUPPORT_EMAIL")
    if not support:
        return
    utils.sendQMsgStorage(
        utils.get_conn_str(),
        os.getenv("EMAIL_QUEUE", "emails"),
        {"to": support, "subject": subject, "body": body},
    )


# @desc process one received message.
#       The message is only deleted after it was handled (or found to be a
#       duplicate). On failure it is left alone: when the visibility timeout
#       ends it shows up again and is retried.
def process_message(channel, msg, queue_client, poison_client, db_conn):
    logging.debug(f"[{channel}] message {msg.id} attempt {msg.dequeue_count}")

    # 1. too many attempts -> poison queue
    if should_poison(msg):
        reason = f"Failed {msg.dequeue_count - 1} times"
        logging.warning(f"[{channel}] {msg.id} -> poison: {reason}")
        utils.moveToPoison(queue_client, poison_client, msg, reason)
        notify_support(f"Queue worker: {channel} message to poison", reason)
        return POISON

    handler = handlers.get_handler(channel)

    # 2. bad JSON or schema -> poison queue now, a retry will not fix it
    try:
        data = handler.validate(utils.parse_message(msg.content))
    except utils.InvalidMessage as e:
        logging.error(f"[{channel}] {msg.id} invalid -> poison: {e}")
        utils.moveToPoison(queue_client, poison_client, msg, f"Invalid: {e}")
        return POISON

    # 3. already sent (redelivery or producer sent it twice) -> just complete it
    key = message_key(data, msg)
    if controllers.checkSent(db_conn, key):
        logging.info(f"[{channel}] {key} already sent, completing")
        utils.deleteQMsgStorage(queue_client, msg)
        return DUPLICATE

    # 4. send
    try:
        result = handler.handle(data)
    except Exception as e:
        logging.error(f"[{channel}] {key} handler error: {e}")
        result = None

    if not result:
        logging.warning(f"[{channel}] {key} failed, will retry after timeout")
        return RETRY

    # 5. record first, then delete. If the delete fails the message comes
    #    back, but step 3 stops it from being sent again.
    controllers.insertSent(db_conn, {"id": key, "channel": channel, **result})
    utils.deleteQMsgStorage(queue_client, msg)
    logging.info(f"[{channel}] {key} sent to {result.get('recipient')}")
    return SENT


# @desc drain one queue in batches. Returns a count per outcome.
def process_queue(
    channel,
    queue_client,
    poison_client,
    db_conn,
    batch_size=5,
    visibility_timeout=60,
):
    counts = {SENT: 0, DUPLICATE: 0, RETRY: 0, POISON: 0}
    seen = set()

    received_msgs = utils.getQMsgStorage(
        None, None, batch_size, visibility_timeout, queue_client=queue_client
    )
    while received_msgs:
        logging.debug(f"[{channel}] received {len(received_msgs)} messages")
        for msg in received_msgs:
            seen.add(msg.id)
            outcome = process_message(
                channel, msg, queue_client, poison_client, db_conn
            )
            counts[outcome] += 1

        received_msgs = utils.getQMsgStorage(
            None, None, batch_size, visibility_timeout, queue_client=queue_client
        )
        # a failed message can come back in this same run if the visibility
        # timeout is short; leave it for the next run instead of spinning
        if received_msgs and all(m.id in seen for m in received_msgs):
            break

    return counts
