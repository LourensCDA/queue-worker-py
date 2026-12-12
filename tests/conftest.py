import os
import sys
import json
import itertools
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import utils  # noqa: E402
import models  # noqa: E402

_ids = itertools.count(1)


class FakeMsg:
    """Stand-in for azure.storage.queue.QueueMessage"""

    def __init__(self, content, dequeue_count=1, id=None):
        self.content = content if isinstance(content, str) else json.dumps(content)
        self.dequeue_count = dequeue_count
        self.id = id or f"qmsg-{next(_ids)}"


class FakeQueueClient:
    """Records what the worker does to the queue. No network."""

    def __init__(self, messages=None):
        self.messages = list(messages or [])
        self.sent = []
        self.deleted = []

    def send_message(self, content):
        self.sent.append(content)

    def delete_message(self, msg):
        self.deleted.append(msg.id)
        self.messages = [m for m in self.messages if m.id != msg.id]

    def receive_messages(self, max_messages=5, visibility_timeout=None):
        return iter(self.messages[:max_messages])


@pytest.fixture
def db():
    conn = utils.orm_conn("sqlite://", models.metadata)
    yield conn
    conn.close()


@pytest.fixture
def queues():
    return FakeQueueClient(), FakeQueueClient()


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for key in ["MAX_DEQUEUE", "SMS_PROVIDER", "SUPPORT_EMAIL", "EMAIL_QUEUE", "SMS_QUEUE"]:
        monkeypatch.delenv(key, raising=False)
