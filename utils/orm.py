import logging
from sqlalchemy import create_engine


# @desc open a database connection and create the tables if needed
def db_conn(conn_str, metadata=None):
    try:
        engine = create_engine(conn_str)
        if metadata is not None:
            metadata.create_all(engine)
        return engine.connect()
    except Exception as error:
        logging.error(error)
        raise
