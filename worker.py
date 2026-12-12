import os
import time
import logging
import dotenv
import schedule
import utils
import models
import handlers
import processor


dotenv.load_dotenv(verbose=True)

# set logging level
utils.set_log_lvl(
    os.getenv("LOG_LEVEL"),
    use_sqlite=os.getenv("LOG_SQLITE", "False") == "True",
    db_path="queue_logs",
)

CONN_STR = utils.get_conn_str()
SEND_WINDOW = os.getenv("SEND_WINDOW", "mon-fri 08:00-17:00;sat 08:00-13:00")
WINDOW_CHANNELS = [
    c.strip() for c in os.getenv("WINDOW_CHANNELS", "sms").split(",") if c.strip()
]
BATCH_SIZE = int(os.getenv("BATCH_SIZE", "5"))
VISIBILITY_TIMEOUT = int(os.getenv("VISIBILITY_TIMEOUT", "60"))
POLL_SECONDS = int(os.getenv("POLL_SECONDS", "30"))

os.makedirs("temp", exist_ok=True)
db_conn = utils.orm_conn(
    os.getenv("DATABASE_URL", "sqlite:///temp/queue_worker.db"), models.metadata
)


# @desc build the queue and poison queue clients for every channel
def setup_channels():
    channels = []
    for ch in handlers.get_channels():
        poison_name = utils.poison_queue_name(ch["queue"])
        utils.createQStorage(CONN_STR, ch["queue"])
        utils.createQStorage(CONN_STR, poison_name)
        ch["client"] = utils.getQClient(CONN_STR, ch["queue"])
        ch["poison_client"] = utils.getQClient(CONN_STR, poison_name)
        channels.append(ch)
    return channels


channels = setup_channels()


def main():
    now = utils.current_local_time()
    for ch in channels:
        try:
            # outside the sending window the messages just wait on the queue
            if ch["channel"] in WINDOW_CHANNELS and not utils.in_send_window(
                now, SEND_WINDOW
            ):
                logging.debug(
                    f"[{ch['channel']}] outside send window ({now:%a %H:%M})"
                )
                continue

            counts = processor.process_queue(
                ch["channel"],
                ch["client"],
                ch["poison_client"],
                db_conn,
                batch_size=BATCH_SIZE,
                visibility_timeout=VISIBILITY_TIMEOUT,
            )
            if any(counts.values()):
                logging.info(f"[{ch['channel']}] {counts}")
        except Exception as e:
            # one broken channel must not stop the others
            logging.error(f"[{ch['channel']}] {e}")


if __name__ == "__main__":
    main()
    schedule.every(POLL_SECONDS).seconds.do(main)

    # this will run the schedule jobs in a loop if something is scheduled
    while True:
        n = schedule.idle_seconds()
        if n is None:
            # no more jobs
            break
        elif n > 0:
            # sleep exactly the right amount of time
            time.sleep(n)
        schedule.run_pending()
