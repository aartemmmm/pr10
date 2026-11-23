"""Контекст бизнес-операции и ASGI middleware: ID из заголовка до consumer."""

import re
import time
from contextlib import contextmanager
from contextvars import ContextVar
from uuid import uuid4

_context = ContextVar("operation_context", default=None)
_PATTERN = re.compile(r"^[A-Za-z0-9._:-]{1,128}$")


def correlation_id():
    """Прочитать ID текущего запроса/сообщения без глобального состояния потока."""
    return (_context.get() or {}).get("correlation_id")


def valid_id(value):
    """Ограничить длину и символы входящего ID; некорректный заменить UUID."""
    return (
        value if isinstance(value, str) and _PATTERN.fullmatch(value) else str(uuid4())
    )


@contextmanager
def operation_context(value):
    """Изолировать обработку сообщения и обязательно вернуть прежний контекст."""
    token = _context.set({"correlation_id": valid_id(value)})
    try:
        yield
    finally:
        _context.reset(token)


def bind_order(order):
    """Восстановить канонический ID заказа, не перепривязывая его новым заголовком.

    Словарь контекста передаётся и в threadpool FastAPI. Изменение его поля
    увидит middleware ответа, даже если сервис выполняется в другом потоке.
    """
    value = getattr(order, "correlation_id", None) or correlation_id() or str(uuid4())
    if hasattr(order, "correlation_id"):
        order.correlation_id = value
    state = _context.get()
    if state is not None:
        state["correlation_id"] = value
        if getattr(order, "id", None) is not None:
            state["order_id"] = order.id
    return value


class CorrelationMiddleware:
    """Вернуть ID в каждом HTTP-ответе и записать завершение запроса в JSON.

    Ошибка 500 обрабатывается здесь, пока контекст операции ещё доступен.
    Она фиксируется в Sentry и JSON; затем возвращается ответ с тем же ID.
    """

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        from app.core.logging import get_logger
        from app.core.tracing import trace_fields
        from app.core.sentry import capture_error
        from starlette.responses import JSONResponse

        incoming = (
            dict(scope.get("headers", []))
            .get(b"x-correlation-id", b"")
            .decode("latin-1")
        )
        state = scope.setdefault("state", {})
        state["correlation_id"] = valid_id(incoming)
        state["url"] = scope.get("path", "/")
        token = _context.set(state)
        started = time.perf_counter()
        status, response_started = 500, False
        logger = get_logger()

        async def send_with_id(message):
            nonlocal status, response_started
            if message["type"] == "http.response.start":
                response_started = True
                status = message["status"]
                state.update(trace_fields())
                headers = [
                    (k, v)
                    for k, v in message.get("headers", [])
                    if k.lower() not in (b"x-correlation-id", b"x-trace-id")
                ]
                headers.append((b"x-correlation-id", state["correlation_id"].encode()))
                if state.get("trace_id"):
                    headers.append((b"x-trace-id", state["trace_id"].encode()))
                message = {**message, "headers": headers}
            await send(message)

        try:
            await self.app(scope, receive, send_with_id)
        except Exception as error:
            state.update(trace_fields())
            event_id = capture_error(error, state)
            logger.exception(
                "http_request_failed",
                error_type=type(error).__name__,
                **{k: state[k] for k in ("trace_id", "span_id") if k in state}
            )
            if response_started:
                raise
            response = JSONResponse(
                {
                    "detail": "Внутренняя ошибка сервера",
                    "correlation_id": state["correlation_id"],
                    "sentry_event_id": event_id,
                },
                status_code=500,
            )
            await response(scope, receive, send_with_id)
        finally:
            route = scope.get("route")
            logger.info(
                "http_request_finished",
                method=scope["method"],
                handler=getattr(route, "path", "unmatched"),
                status=status,
                duration_ms=round((time.perf_counter() - started) * 1000, 3),
                **{k: state[k] for k in ("trace_id", "span_id") if k in state}
            )
            _context.reset(token)
