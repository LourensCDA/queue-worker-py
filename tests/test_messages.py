import pytest
import utils
from azure.storage.queue import TextBase64EncodePolicy, TextBase64DecodePolicy


def test_parse_valid_json():
    assert utils.parse_message('{"a": 1}') == {"a": 1}


@pytest.mark.parametrize("content", ["not json", "[1, 2]", "", None])
def test_parse_invalid(content):
    with pytest.raises(utils.InvalidMessage):
        utils.parse_message(content)


def test_email_valid():
    data = {"to": "a@example.com, b@example.com", "subject": "Hi", "body": "<p>x</p>"}
    assert utils.validate_email_msg(data) is data


@pytest.mark.parametrize(
    "data",
    [
        {"subject": "Hi", "body": "x"},
        {"to": "a@example.com", "body": "x"},
        {"to": "a@example.com", "subject": "Hi", "body": ""},
        {"to": "nope", "subject": "Hi", "body": "x"},
        {"to": "a@example.com", "subject": "Hi", "body": "x", "cc": "bad"},
    ],
)
def test_email_invalid(data):
    with pytest.raises(utils.InvalidMessage):
        utils.validate_email_msg(data)


def test_sms_valid_defaults_provider(monkeypatch):
    monkeypatch.setenv("SMS_PROVIDER", "console")
    data = utils.validate_sms_msg({"cell_no": "27000000001", "msg": "hi"})
    assert data["provider"] == "console"


@pytest.mark.parametrize(
    "data",
    [
        {"msg": "hi"},
        {"cell_no": "27000000001"},
        {"cell_no": "12ab", "msg": "hi"},
        {"cell_no": "27000000001", "msg": "hi", "provider": "pigeon"},
    ],
)
def test_sms_invalid(data):
    with pytest.raises(utils.InvalidMessage):
        utils.validate_sms_msg(data)


def test_send_and_receive_use_same_encoding():
    # what the producer puts on the wire must decode to the same JSON
    text = '{"to": "a@example.com", "body": "Rand R100 – café"}'
    encoded = TextBase64EncodePolicy().encode(text)
    assert encoded != text
    decoded = TextBase64DecodePolicy().decode(encoded, None)
    assert decoded == text


def test_send_dict_is_json(queues):
    client, _ = queues
    assert utils.sendQMsgStorage(None, None, {"a": 1}, queue_client=client)
    assert client.sent == ['{"a": 1}']


def test_email_build_has_plain_and_html():
    mime = utils.email_build(
        utils.EmailMsg(to="a@example.com", subject="S", body="<b>Hello</b>")
    )
    parts = [p.get_content_type() for p in mime.get_payload()]
    assert parts == ["text/plain", "text/html"]
    assert mime.get_payload()[0].get_payload() == "Hello"
