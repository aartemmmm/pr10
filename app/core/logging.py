"""Единые JSON-логи приложения и стандартных библиотек в stdout."""

import logging
import os
import sys
import structlog
from app.core.correlation import correlation_id
from app.core.tracing import trace_fields


def enrich(logger, method, event):
    """Добавить сервис и активную корреляцию; исключить секретные поля верхнего уровня."""
    event.setdefault("service", os.getenv("SERVICE_NAME", "sirius-api"))
    event.setdefault("correlation_id", correlation_id())
    for key, value in trace_fields().items():
        event.setdefault(key, value)
    for key in ("authorization", "password", "token", "dsn", "SENTRY_DSN"):
        event.pop(key, None)
    return event


def setup_logging():
    """Привести structlog и logging/Uvicorn к одному формату без двойных handler'ов."""
    shared = [
        structlog.stdlib.add_log_level,
        structlog.processors.TimeStamper(fmt="iso", utc=True),
        enrich,
    ]
    formatter = structlog.stdlib.ProcessorFormatter(
        foreign_pre_chain=shared,
        processors=[
            structlog.stdlib.ProcessorFormatter.remove_processors_meta,
            structlog.processors.format_exc_info,
            structlog.processors.JSONRenderer(ensure_ascii=False),
        ],
    )
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(formatter)
    logging.basicConfig(handlers=[handler], level=logging.INFO, force=True)
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        log = logging.getLogger(name)
        log.handlers = []
        log.propagate = True
    for name in ("sqlalchemy.engine", "httpx", "httpcore", "elastic_transport"):
        logging.getLogger(name).setLevel(logging.WARNING)
    structlog.configure(
        processors=[
            *shared,
            structlog.stdlib.PositionalArgumentsFormatter(),
            structlog.stdlib.ProcessorFormatter.wrap_for_formatter,
        ],
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
        cache_logger_on_first_use=False,
    )


def get_logger():
    """Получить структурированный логгер с контекстом текущей операции."""
    return structlog.get_logger("sirius")


setup_logging()
