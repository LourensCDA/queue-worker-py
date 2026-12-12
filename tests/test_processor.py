import json
import pytest
import handlers
import processor
import controllers
from conftest import FakeMsg, FakeQueueClient

EMAIL = {"id": "e1", "to": "a@example.com", "subject": "Hi", "body": "<p>x</p>"}
SMS = {"id": "s1", "cell_no": "27000000001", "msg": "hi", "provider": "console"}


@pytest.fixture
def ok_handlers(monkeypatch):
    """Replace the real send with a recorder"""
    calls = []

    def fake(channel):
        def handle(data):
            calls.append((channel, data.get("id")))
            return {"recipient": "x", "provider": "fake", "provider_msg_id": "p1"}

        return handle

    monkeypatch.setattr(handlers.email_handler, "handle", fake("email"))
    monkeypatch.setattr(handlers.sms_handler, "handle", fake("sms"))
    return calls


# --- poison decision -------------------------------------------------------


@pytest.mark.parametrize("count,expected", [(1, False), (5, False), (6, True)])
def test_should_poison_default(count, expected):
    assert processor.should_poison(FakeMsg("{}", dequeue_count=count)) is expected


def test_should_poison_env(monkeypatch):
    monkeypatch.setenv("MAX_DEQUEUE", "2")
    assert processor.should_poison(FakeMsg("{}", dequeue_count=3)) is True
    assert processor.should_poison(FakeMsg("{}", dequeue_count=2)) is False


def test_too_many_attempts_moves_to_poison(db, queues, ok_handlers):
    client, poison = queues
    msg = FakeMsg(EMAIL, dequeue_count=6)
    assert processor.process_message("email", msg, client, poison, db) == processor.POISON
    assert client.deleted == [msg.id]
    moved = json.loads(poison.sent[0])
    assert moved["queue_msg_id"] == msg.id
    assert json.loads(moved["content"])["id"] == "e1"
    assert ok_handlers == []  # never sent


def test_invalid_message_goes_to_poison_first_time(db, queues, ok_handlers):
    client, poison = queues
    msg = FakeMsg("not json")
    assert processor.process_message("sms", msg, client, poison, db) == processor.POISON
    assert client.deleted == [msg.id]
    assert "Invalid" in json.loads(poison.sent[0])["reason"]


# --- delete only after success ----------------------------------------------


def test_success_records_then_deletes(db, queues, ok_handlers):
    client, poison = queues
    msg = FakeMsg(SMS)
    assert processor.process_message("sms", msg, client, poison, db) == processor.SENT
    assert client.deleted == [msg.id]
    assert controllers.checkSent(db, "s1")
    assert poison.sent == []


def test_failure_leaves_message_on_queue(db, queues, monkeypatch):
    client, poison = queues
    monkeypatch.setattr(handlers.sms_handler, "handle", lambda data: None)
    msg = FakeMsg(SMS)
    assert processor.process_message("sms", msg, client, poison, db) == processor.RETRY
    assert client.deleted == []
    assert poison.sent == []
    assert not controllers.checkSent(db, "s1")


def test_handler_exception_is_a_retry(db, queues, monkeypatch):
    client, poison = queues

    def boom(data):
        raise ConnectionError("SMTP down")

    monkeypatch.setattr(handlers.email_handler, "handle", boom)
    msg = FakeMsg(EMAIL)
    assert processor.process_message("email", msg, client, poison, db) == processor.RETRY
    assert client.deleted == []


# --- idempotency ------------------------------------------------------------


def test_redelivered_message_not_sent_twice(db, queues, ok_handlers):
    client, poison = queues
    processor.process_message("sms", FakeMsg(SMS), client, poison, db)
    again = FakeMsg(SMS, dequeue_count=2)
    assert processor.process_message("sms", again, client, poison, db) == processor.DUPLICATE
    assert ok_handlers == [("sms", "s1")]
    assert again.id in client.deleted


def test_new_message_same_number_is_sent(db, queues, ok_handlers):
    client, poison = queues
    processor.process_message("sms", FakeMsg(SMS), client, poison, db)
    second = dict(SMS, id="s2")
    assert processor.process_message("sms", FakeMsg(second), client, poison, db) == processor.SENT
    assert ok_handlers == [("sms", "s1"), ("sms", "s2")]


def test_queue_msg_id_used_when_no_producer_id(db, queues, ok_handlers):
    client, poison = queues
    data = {k: v for k, v in SMS.items() if k != "id"}
    msg = FakeMsg(data, id="queue-id-1")
    processor.process_message("sms", msg, client, poison, db)
    assert controllers.checkSent(db, "queue-id-1")


# --- dispatch ---------------------------------------------------------------


def test_dispatch_routes_by_channel(db, queues, ok_handlers):
    client, poison = queues
    processor.process_message("email", FakeMsg(EMAIL), client, poison, db)
    processor.process_message("sms", FakeMsg(SMS), client, poison, db)
    assert ok_handlers == [("email", "e1"), ("sms", "s1")]


def test_email_payload_on_sms_channel_is_invalid(db, queues, ok_handlers):
    client, poison = queues
    assert processor.process_message("sms", FakeMsg(EMAIL), client, poison, db) == processor.POISON
    assert ok_handlers == []


def test_unknown_channel():
    with pytest.raises(KeyError):
        handlers.get_handler("fax")


def test_channels_from_env(monkeypatch):
    monkeypatch.setenv("EMAIL_QUEUE", "mail-out")
    assert {"channel": "email", "queue": "mail-out"} in handlers.get_channels()


def test_sms_handler_console_provider():
    result = handlers.sms_handler.handle(dict(SMS))
    assert result["recipient"] == "27000000001"
    assert result["provider_msg_id"].startswith("console-")


# --- draining a queue -------------------------------------------------------


def test_process_queue_drains_and_counts(db, ok_handlers):
    msgs = [FakeMsg(SMS), FakeMsg(dict(SMS, id="s2")), FakeMsg("bad"), FakeMsg(SMS)]
    client, poison = FakeQueueClient(msgs), FakeQueueClient()
    counts = processor.process_queue("sms", client, poison, db, batch_size=2)
    assert counts == {"sent": 2, "duplicate": 1, "retry": 0, "poison": 1}
    assert client.messages == []


def test_process_queue_stops_on_failed_messages(db, queues, monkeypatch):
    monkeypatch.setattr(handlers.sms_handler, "handle", lambda data: None)
    client, poison = FakeQueueClient([FakeMsg(SMS)]), FakeQueueClient()
    counts = processor.process_queue("sms", client, poison, db)
    assert counts["retry"] == 1
    assert len(client.messages) == 1
