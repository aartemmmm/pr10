"""Совместимость логгеров трекинга с единым JSON-форматом приложения."""

import logging
from app.core.logging import setup_logging


def practice_logger(name):
    """Использовать общий root handler, сохраняя поддержку старых сообщений с %s."""
    logger = logging.getLogger("sirius." + name)
    logger.handlers = []
    logger.propagate = True
    logger.setLevel(logging.INFO)
    return logger
