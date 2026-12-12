# Queue worker (e-mail and SMS)

One worker that sends e-mails and SMS messages from Azure Storage Queues.
It is a small, readable example of how to work with a queue safely:

- messages are only deleted **after** they were sent (no lost messages)
- failed messages are retried, and after `MAX_DEQUEUE` attempts they move to a **poison queue**
- a message id makes sending **idempotent**, so a redelivered message is not sent twice
- one shared, configurable **sending window**
- one worker with a **handler per channel** instead of a copy of the worker per channel

It runs locally without any cloud account: [Azurite](https://learn.microsoft.com/azure/storage/common/storage-use-azurite) emulates Azure Storage and [Mailpit](https://mailpit.axllent.org/) catches the e-mails.

```mermaid
flowchart LR
    P["enqueue.py<br/>(producer)"] -->|JSON + id| QE[(emails)]
    P -->|JSON + id| QS[(sms)]
    QE --> W["worker.py"]
    QS --> W
    W -->|validate, check id| H{handler}
    H -->|email| SMTP["SMTP"]
    H -->|sms| SMS["SMS provider<br/>(console / http)"]
    W -.->|invalid or too many attempts| PE[(emails-poison)]
    W -.-> PS[(sms-poison)]
    W --- DB[("SQLite<br/>sent messages")]
```

```text
producer --> queue --> worker --(validate, already sent?)--> handler --> SMTP / SMS
                         |                                     |
                         |  fail: leave it, it comes back      |  ok: record id, delete
                         +--> <queue>-poison  (invalid, or dequeue_count > MAX_DEQUEUE)
```

## INSTALL

```powershell
pip install pipenv
pipenv install --dev
```

Start Azurite and Mailpit:

```powershell
docker compose up -d
```

Or only the queue emulator:

```powershell
docker run -p 10001:10001 mcr.microsoft.com/azure-storage/azurite azurite-queue --queueHost 0.0.0.0
```

No Docker? `npm install -g azurite` then `azurite-queue --disableTelemetry`.

Copy `.env.example` to `.env`. With `AZ_STORAGE_CONN` left empty the code uses the well-known Azurite development connection string.

## USAGE

Run the worker:

```powershell
pipenv run python worker.py
```

Put messages on the queue (in another terminal):

```powershell
pipenv run python enqueue.py email --to jane.doe@example.com --subject "Hello" --body "<p>Hi Jane</p>"
pipenv run python enqueue.py sms --cell-no 27000000001 --msg "Your code is 1234"
pipenv run python enqueue.py file samples/messages.json
```

`samples/messages.json` shows every case: a normal e-mail and SMS, the same id sent twice (sent once), and an invalid e-mail address (goes to `emails-poison`).

Open <http://localhost:8025> to see the e-mails in Mailpit. SMS messages are written to the log by the `console` provider.

SMS only goes out inside `SEND_WINDOW`. To try it at night set `SEND_WINDOW=always`.

### Message format

Messages are JSON. The producer adds an `id` (uuid4) if you do not give one.

```json
{"id": "6f1c...", "to": "jane.doe@example.com", "subject": "Hello", "body": "<p>Hi</p>", "cc": null, "reply_to": null, "from": null}
```

```json
{"id": "order-1001-shipped", "cell_no": "27000000001", "msg": "Order 1001 has shipped.", "provider": "console"}
```

Required: `to`, `subject`, `body` for e-mail; `cell_no`, `msg` for SMS. `provider` defaults to `SMS_PROVIDER`.

### Adding a channel or provider

- **SMS provider**: write `mySend(msg, dest)` in `utils/sms_helper.py` that returns `{"msg_id": ...}` or `None`, and add it to `SMS_PROVIDERS`. Real gateways (SMSPortal, BulkSMS, ...) plug in this way.
- **Channel**: add a module in `handlers/` with `CHANNEL`, `validate(data)` and `handle(data)`, register it in `handlers/__init__.py` and add its queue to `get_channels()`.

### Run as a service

`daemon/queue-worker.service` is a systemd unit example.

## TESTS

```powershell
pipenv run pytest > test-results.txt
```

The tests need no network: the queue client and messages are fakes, the database is in-memory SQLite.

Make sure dev dependencies are installed

```powershell
pipenv install --dev
```

## ENVIRONMENT VARIABLES

```powershell
LOG_LEVEL=
LOG_SQLITE=
AZ_STORAGE_CONN=
EMAIL_QUEUE=
SMS_QUEUE=
POLL_SECONDS=
BATCH_SIZE=
VISIBILITY_TIMEOUT=
MAX_DEQUEUE=
SEND_WINDOW=
WINDOW_CHANNELS=
TIMEZONE=
DATABASE_URL=
SUPPORT_EMAIL=
SMTP_HOST=
SMTP_PORT=
SMTP_USER=
SMTP_PWD=
SMTP_STARTTLS=
FROM_EMAIL=
SMS_PROVIDER=
SMS_HTTP_URL=
SMS_HTTP_TOKEN=
```

_LOG_LEVEL_ DEBUG, INFO, WARNING, ERROR, CRITICAL. _LOG_SQLITE_ `True` writes logs to `logs/queue_logs_<date>.db`.

_AZ_STORAGE_CONN_ Storage account connection string. Empty = Azurite.

_EMAIL_QUEUE_, _SMS_QUEUE_ Queue names (default `emails`, `sms`). Each gets a `<name>-poison` queue.

_POLL_SECONDS_ How often the worker checks the queues (default 30). _BATCH_SIZE_ Messages per receive (default 5, max 32).

_VISIBILITY_TIMEOUT_ Seconds a received message stays hidden (default 60). Must be longer than it takes to send one batch, otherwise a slow message shows up again while it is still being sent.

_MAX_DEQUEUE_ Attempts before a message moves to the poison queue (default 5).

_SEND_WINDOW_ When messages may go out, in `TIMEZONE` (default `Africa/Johannesburg`). Rules split by `;`, days as `mon-fri` or `sat,sun`, start inclusive, end exclusive. Example `mon-fri 08:00-17:00;sat 08:00-13:00`, or `always`.

_WINDOW_CHANNELS_ Channels that follow the window (default `sms`; e-mail is sent any time).

_DATABASE_URL_ SQLAlchemy URL for the sent-message table (default `sqlite:///temp/queue_worker.db`).

_SUPPORT_EMAIL_ If set, the worker queues an e-mail here when a message goes to the poison queue.

_SMTP_*_ SMTP server. Defaults are Mailpit (`localhost:1025`, no login, no TLS). For a real server set the login and `SMTP_STARTTLS=True`.

_SMS_PROVIDER_ `console` (log only, default) or `http`. _SMS_HTTP_URL_, _SMS_HTTP_TOKEN_ for the generic HTTP provider: it POSTs `{"to": ..., "body": ...}` with a bearer token.

## WHAT CHANGED FROM THE ORIGINAL DESIGN AND WHY

This project started as two production workers, one for e-mail and one for SMS, that read from Azure Storage Queues. They worked, but had the usual first-version queue problems. Each one is fixed here.

**1. Messages were deleted when received, before they were sent.**
The receive helper called `delete_message` straight after `receive_messages`. If the process crashed, the SMTP server was down or the SMS gateway returned an error, the message was already gone (at-most-once delivery).
Now `getQMsgStorage` only receives, with a visibility timeout. The worker deletes a message after it was sent and recorded. On failure it does nothing: when the timeout runs out the message is visible again and is retried (at-least-once delivery).

**2. No poison message handling.**
A message that could never be sent was either lost (see 1) or, once deletion moved, would be retried forever.
Now every message carries `dequeue_count`. After `MAX_DEQUEUE` attempts it is copied to `<queue>-poison` with the reason and attempt count, and deleted from the main queue. Messages that can never work (bad JSON, missing fields, invalid address) skip the retries and go to poison on the first attempt.

**3. The SMS duplicate check used the cell number.**
To stop double sends, the SMS worker stored every cell number it sent to in a local SQLite file and skipped any later message to that number. That blocked every future SMS to the same person, forever.
Now the duplicate check uses a message id. The producer sets `id` (uuid4 by default, or a business key like `order-1001-shipped`); if it is missing the queue message id is used, which stays the same across redeliveries. The sent-message table (`models/comms.py`) has the id as primary key. A redelivered message is completed without sending again; a new message to the same number goes out.
Order matters: send, record the id, then delete. If the delete fails the message comes back and the id check stops a second send.

**4. Business hours were written twice, slightly differently.**
One worker stopped at 17:00 (`hour >= 17`), the other at 18:00 (`hour > 17`), and the hours were hard-coded. The workers also slept inside the job to wait out the night.
Now there is one `in_send_window()` in `utils/general.py`, configured with `SEND_WINDOW` and `TIMEZONE`, and tested. Outside the window the worker does not receive from that queue at all, so the messages wait safely.

**5. Two near-identical workers.**
The two scripts shared the receive loop, logging, error handling and schedule, and differed only in the send step.
Now there is one `worker.py` with a handler per channel (`handlers/email_handler.py`, `handlers/sms_handler.py`). Each handler validates its own schema and sends. SMS providers share one `send(msg, dest)` shape instead of an `if/elif` per provider in the loop.

**6. The sending side was not part of the project.**
Now `enqueue.py` shows the producer, and both sides use the same queue client with `TextBase64EncodePolicy` / `TextBase64DecodePolicy`, so what goes in is exactly what comes out (unicode included).

Smaller changes: the queue client is created once per channel, the queues and poison queues are created on start (Azurite starts empty), a failed channel does not stop the others, and a failed message is not retried in a tight loop within the same run.

## NOTES

- At-least-once means a message can still be sent twice in one narrow case: the process dies after the provider accepted the message and before the id was recorded. Closing that gap needs the provider to accept an idempotency key.
- The worker processes messages one by one. For more throughput run more workers: the visibility timeout makes sure two workers do not take the same message.
- Inspect the poison queue with Azure Storage Explorer (it connects to Azurite too), fix the cause, and re-queue the `content` field with `enqueue.py`.
- Storage Queues are simple and cheap. If you need ordering, sessions or a built-in dead-letter queue, look at Azure Service Bus.

## LICENSE

MIT
