"""
Producer: put e-mail or SMS messages on the queue.

    pipenv run python enqueue.py email --to jane@example.com --subject Hi --body "<p>Hello</p>"
    pipenv run python enqueue.py sms --cell-no 27000000001 --msg "Your code is 1234"
    pipenv run python enqueue.py file samples/messages.json
"""
import os
import sys
import json
import uuid
import logging
import argparse
import dotenv
import utils


def build_email(args):
    msg = {"to": args.to, "subject": args.subject, "body": args.body}
    if args.cc:
        msg["cc"] = args.cc
    if args.reply_to:
        msg["reply_to"] = args.reply_to
    return msg


def build_sms(args):
    msg = {"cell_no": args.cell_no, "msg": args.msg}
    if args.provider:
        msg["provider"] = args.provider
    return msg


# @desc give a message an id (the worker uses it for duplicate protection)
#       and pick the queue for its channel
def prepare(channel, msg):
    msg = dict(msg)
    msg.setdefault("id", str(uuid.uuid4()))
    if channel == "email":
        queue = os.getenv("EMAIL_QUEUE", "emails")
    elif channel == "sms":
        queue = os.getenv("SMS_QUEUE", "sms")
    else:
        raise ValueError(f"Unknown channel: {channel}")
    return queue, msg


def enqueue(channel, msg, connstr=None):
    queue, msg = prepare(channel, msg)
    connstr = connstr or utils.get_conn_str()
    utils.createQStorage(connstr, queue)
    if utils.sendQMsgStorage(connstr, queue, msg):
        logging.info(f"Queued {channel} {msg['id']} on '{queue}'")
        return msg["id"]
    return None


def parse_args(argv):
    parser = argparse.ArgumentParser(description="Put messages on the queue")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("email", help="queue one e-mail")
    p.add_argument("--to", required=True)
    p.add_argument("--subject", required=True)
    p.add_argument("--body", required=True)
    p.add_argument("--cc")
    p.add_argument("--reply-to")
    p.add_argument("--id", help="your own message id (default: new uuid4)")

    p = sub.add_parser("sms", help="queue one SMS")
    p.add_argument("--cell-no", required=True)
    p.add_argument("--msg", required=True)
    p.add_argument("--provider", help="console or http (default SMS_PROVIDER)")
    p.add_argument("--id", help="your own message id (default: new uuid4)")

    p = sub.add_parser(
        "file", help='queue messages from a JSON list of {"channel": ..., ...}'
    )
    p.add_argument("path")

    return parser.parse_args(argv)


def main(argv=None):
    dotenv.load_dotenv(verbose=True)
    utils.set_log_lvl(os.getenv("LOG_LEVEL", "INFO"))
    args = parse_args(argv)

    if args.command == "file":
        with open(args.path, encoding="utf-8") as f:
            items = json.load(f)
        ok = 0
        for item in items:
            item = dict(item)
            channel = item.pop("channel")
            if enqueue(channel, item):
                ok += 1
        logging.info(f"Queued {ok} of {len(items)} messages")
        return 0 if ok == len(items) else 1

    msg = build_email(args) if args.command == "email" else build_sms(args)
    if args.id:
        msg["id"] = args.id
    return 0 if enqueue(args.command, msg) else 1


if __name__ == "__main__":
    sys.exit(main())
