import os
import re
import logging
import sqlite3
from datetime import datetime, time as dt_time
import pytz


class SQLiteHandler(logging.Handler):
    """
    Logging handler that writes logs to a SQLite database
    """

    def __init__(self, db_path):
        logging.Handler.__init__(self)
        self.db_path = db_path
        conn = sqlite3.connect(self.db_path)
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS logs (
                timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
                level VARCHAR(10),
                message TEXT
            )
        """
        )
        conn.commit()
        conn.close()

    def emit(self, record):
        conn = None
        try:
            conn = sqlite3.connect(self.db_path)
            conn.execute(
                "INSERT INTO logs (level, message) VALUES (?, ?)",
                (record.levelname, self.format(record)),
            )
            conn.commit()
        except Exception as e:
            print(f"Error writing to SQLite database: {e}")
        finally:
            if conn:
                conn.close()


def set_log_lvl(level="INFO", use_sqlite=False, db_path="logs"):
    """
    Set the logging level, optionally logging to logs/<db_path>_<date>.db
    """
    level = level.upper() if level else "INFO"
    if level not in ["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]:
        raise ValueError(f"Invalid log level: {level}")
    level = getattr(logging, level)

    # Clear any existing handlers
    for handler in logging.root.handlers[:]:
        logging.root.removeHandler(handler)

    formatter = logging.Formatter("%(asctime)s - %(levelname)s - %(message)s")
    logging.root.setLevel(level)

    if use_sqlite:
        logs_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), "logs")
        os.makedirs(logs_dir, exist_ok=True)
        db_full_path = os.path.join(
            logs_dir, f"{db_path}_{datetime.now().strftime('%Y%m%d')}.db"
        )
        handler = SQLiteHandler(db_full_path)
    else:
        handler = logging.StreamHandler()

    handler.setFormatter(formatter)
    logging.root.addHandler(handler)

    # the Azure SDK logs every HTTP request at INFO, keep that out of the way
    logging.getLogger("azure").setLevel(logging.WARNING)
    logging.getLogger("urllib3").setLevel(logging.WARNING)
    logging.debug(f"Logging level set to {logging.getLevelName(level)}")


def current_local_time(tz_name=None):
    return datetime.now(
        pytz.timezone(tz_name or os.getenv("TIMEZONE", "Africa/Johannesburg"))
    )


# --- sending window ---------------------------------------------------------
# One shared format for every channel, e.g.
#   "mon-fri 08:00-17:00;sat 08:00-13:00"
#   "always"
# Start time is inclusive, end time is exclusive.

DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]


def _parse_days(days_str):
    days = set()
    for part in days_str.lower().split(","):
        part = part.strip()
        if "-" in part:
            start, end = part.split("-")
            i, j = DAYS.index(start), DAYS.index(end)
            if i <= j:
                days.update(range(i, j + 1))
            else:
                # wraps around the week, e.g. sat-mon
                days.update(list(range(i, 7)) + list(range(0, j + 1)))
        else:
            days.add(DAYS.index(part))
    return days


def _parse_time(val):
    hour, minute = val.strip().split(":")
    return dt_time(int(hour), int(minute))


def parse_send_window(spec):
    """
    Return a list of (weekday set, start time, end time) or None for "always"
    """
    spec = (spec or "always").strip().lower()
    if spec in ["always", "24/7", ""]:
        return None

    rules = []
    for rule in spec.split(";"):
        rule = rule.strip()
        if not rule:
            continue
        m = re.fullmatch(r"([a-z,\-]+)\s+(\d{1,2}:\d{2})-(\d{1,2}:\d{2})", rule)
        if not m:
            raise ValueError(f"Invalid send window rule: {rule}")
        try:
            days = _parse_days(m.group(1))
        except ValueError:
            raise ValueError(f"Invalid day in send window rule: {rule}")
        rules.append((days, _parse_time(m.group(2)), _parse_time(m.group(3))))
    return rules


def in_send_window(now, spec):
    rules = parse_send_window(spec)
    if rules is None:
        return True

    current = now.time().replace(second=0, microsecond=0)
    for days, start, end in rules:
        if now.weekday() in days and start <= current < end:
            return True
    return False


def valid_email(email):
    if not isinstance(email, str):
        return False
    return re.fullmatch(r"[^@\s,;]+@[^@\s,;]+\.[^@\s,;]+", email.strip()) is not None


def valid_cell_no(cell_no):
    if not isinstance(cell_no, str):
        return False
    return re.fullmatch(r"\+?\d{9,15}", cell_no.strip()) is not None
