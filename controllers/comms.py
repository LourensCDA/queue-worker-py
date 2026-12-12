import logging
from datetime import datetime, timezone
from sqlalchemy import select
from sqlalchemy.dialects.sqlite import insert
from models import SentMsg


# @description: check if a message id was already sent
# @param: db_conn - the database connection
# @param: msg_id - the logical message id
# @return: True if it was sent before
def checkSent(db_conn, msg_id):
    row = db_conn.execute(
        select(SentMsg.id).where(SentMsg.id == str(msg_id))
    ).first()
    return row is not None


# @description: record a sent message
# @param: db_conn - the database connection
# @param: data - dict with id, channel, recipient, provider, provider_msg_id
# @return: True if the record was inserted (False if it already existed)
def insertSent(db_conn, data):
    try:
        values = dict(data)
        values["id"] = str(values["id"])
        values.setdefault("msg_state", "Sent")
        values.setdefault("date_sent", datetime.now(timezone.utc))
        s = insert(SentMsg.__table__).values(values).on_conflict_do_nothing()
        result = db_conn.execute(s)
        db_conn.commit()
        return result.rowcount == 1
    except Exception as e:
        db_conn.rollback()
        logging.error(f"Error inserting sent message: {e}")
    return False
