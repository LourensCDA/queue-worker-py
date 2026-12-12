from sqlalchemy import Column, Text, DateTime
from sqlalchemy.sql import func

from .orm_base import Base


class SentMsg(Base):
    """
    One row per logical message that was sent. The primary key is the
    message id, so this table is also the idempotency store.
    """

    __tablename__ = "sent_msg"

    id = Column(Text, primary_key=True)
    channel = Column(Text)
    recipient = Column(Text)
    provider = Column(Text)
    provider_msg_id = Column(Text)
    msg_state = Column(Text, default="Sent")
    date_sent = Column(DateTime(timezone=True), server_default=func.now())
