"""Отправка реальных ошибок в Sentry с минимальным контекстом операции."""

import sentry_sdk
from app.core.config import settings

_initialized = False


def sanitize(event, hint):
    """Удалить заголовки/тело и персональные поля, сохранив URL и технический ID."""
    request = event.get("request", {})
    for key in ("headers", "data", "cookies", "query_string"):
        request.pop(key, None)
    if "user" in event:
        event["user"] = {k: v for k, v in event["user"].items() if k == "id"}
    return event


def sdk_options():
    """Настройки SDK 3: сбор данных ограничен через новый data_collection.

    В версии 3 удалены send_default_pii и include_local_variables.
    Явные user.id/tags задаются ниже вручную, автосбор отключён.
    """
    return {
        "environment": "lab9",
        "default_integrations": False,
        "auto_enabling_integrations": False,
        "before_send": sanitize,
        "traces_sample_rate": 0,
        "max_request_body_size": "never",
        "data_collection": {
            "user_info": False,
            "stack_frame_variables": False,
            "http_bodies": [],
            "http_headers": {"request": {"mode": "off"}},
            "cookies": {"mode": "off"},
            "url_query_params": {"mode": "off"},
        },
    }


def setup_sentry():
    """Включить SDK при наличии DSN; вручную захватываем ошибки ровно в одном месте."""
    global _initialized
    if _initialized or not settings.SENTRY_DSN:
        return
    sentry_sdk.init(dsn=settings.SENTRY_DSN, **sdk_options())
    _initialized = True


def capture_error(error, state):
    """Отправить исключение в изолированном scope и вернуть ID Sentry либо None."""
    if not settings.SENTRY_DSN:
        return None
    setup_sentry()
    with sentry_sdk.isolation_scope() as scope:
        scope.set_tag("correlation_id", state.get("correlation_id"))
        # Не передаём query string: в нём могут оказаться токены.
        scope.add_event_processor(
            lambda event, hint: {**event, "request": {"url": state.get("url", "/")}}
        )
        if state.get("trace_id"):
            scope.set_tag("trace_id", state["trace_id"])
        if state.get("user_id"):
            scope.set_user({"id": str(state["user_id"])})
        scope.set_context(
            "operation",
            {
                k: state[k]
                for k in ("correlation_id", "order_id", "trace_id")
                if k in state
            },
        )
        return sentry_sdk.capture_exception(error)
