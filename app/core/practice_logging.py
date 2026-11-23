"""Журнал учебной практики: видимые сообщения без токенов и SQL-параметров."""
import logging


def practice_logger(name):
    logger = logging.getLogger("sirius.practice." + name)
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
        logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    logger.propagate = False
    return logger
