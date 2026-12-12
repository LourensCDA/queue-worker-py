import os
import json
import logging
from azure.core.exceptions import ResourceExistsError
from azure.storage.queue import (
    QueueClient,
    TextBase64EncodePolicy,
    TextBase64DecodePolicy,
)

# Well-known Azurite development account. Public, documented by Microsoft,
# only works against the local emulator.
AZURITE_CONN = (
    "DefaultEndpointsProtocol=http;"
    "AccountName=devstoreaccount1;"
    "AccountKey=Eby8vdM02xNOcqFlqUwJPLlmEtlCDXJ1OUzFT50uSRZ6IFsuFq2UVErCz4I6tq/K1SZFPTOtr/KBHBeksoGMGw==;"
    "QueueEndpoint=http://127.0.0.1:10001/devstoreaccount1;"
)


def get_conn_str():
    return os.getenv("AZ_STORAGE_CONN") or AZURITE_CONN


def poison_queue_name(queueName):
    return f"{queueName}-poison"


# @desc create a queue client. The producer and the worker use the SAME encode
#       and decode policy so a message always comes back the way it went in.
def getQClient(connstr, queueName):
    return QueueClient.from_connection_string(
        conn_str=connstr,
        queue_name=queueName,
        message_encode_policy=TextBase64EncodePolicy(),
        message_decode_policy=TextBase64DecodePolicy(),
    )


# create the queue if it does not exist yet (Azurite starts empty)
def createQStorage(connstr, queueName):
    try:
        getQClient(connstr, queueName).create_queue()
        logging.debug(f"Queue created: {queueName}")
    except ResourceExistsError:
        pass
    except Exception as e:
        logging.error(f"Create queue error: {e}")
        return False
    return True


# send message to Azure Storage Queue
def sendQMsgStorage(connstr, queueName, msg, queue_client=None):
    try:
        if queue_client is None:
            queue_client = getQClient(connstr, queueName)

        # dict -> JSON, strings are sent as they are
        if not isinstance(msg, str):
            msg = json.dumps(msg, default=str)

        queue_client.send_message(msg)
        return True
    except Exception as e:
        logging.error(f"Sending error: {e}")
        return False


# @desc get messages from Azure Storage Queue WITHOUT deleting them.
#       Received messages are hidden for visibility_timeout seconds. If the
#       worker does not delete a message in that time it becomes visible again
#       and is retried (at-least-once delivery).
def getQMsgStorage(
    connstr, queueName, max_messages=5, visibility_timeout=60, queue_client=None
):
    try:
        if queue_client is None:
            queue_client = getQClient(connstr, queueName)

        received = queue_client.receive_messages(
            max_messages=max_messages,
            visibility_timeout=visibility_timeout,
        )
        content = []
        for msg in received:
            content.append(msg)
            if len(content) >= max_messages:
                break
        return content
    except Exception as e:
        logging.error(f"Receiving error: {e}")
    return []


# complete a message: only call this once it was processed
def deleteQMsgStorage(queue_client, msg):
    try:
        queue_client.delete_message(msg)
        return True
    except Exception as e:
        logging.error(f"Delete error: {e}")
    return False


# @desc move a message to the poison queue and remove it from the main queue.
#       The original content is kept, with the reason and attempt count added.
def moveToPoison(queue_client, poison_client, msg, reason=""):
    try:
        poison_client.send_message(
            json.dumps(
                {
                    "queue_msg_id": msg.id,
                    "dequeue_count": msg.dequeue_count,
                    "reason": reason,
                    "content": msg.content,
                }
            )
        )
        queue_client.delete_message(msg)
        return True
    except Exception as e:
        logging.error(f"Poison move error: {e}")
    return False
