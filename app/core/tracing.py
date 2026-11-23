"""OpenTelemetry: одинаковый trace проходит через сохранённые заголовки outbox."""

import os
from functools import wraps
from contextlib import contextmanager
from opentelemetry import trace, propagate
from opentelemetry.trace import SpanKind
from app.core.config import settings

_provider = None


def setup_tracing():
    """Один provider на процесс; exporter пишет в локальный Jaeger по OTLP HTTP."""
    global _provider
    if _provider is not None or not settings.OTEL_ENABLED:
        return
    from opentelemetry.sdk.resources import Resource
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import BatchSpanProcessor
    from opentelemetry.sdk.trace.sampling import ParentBased, ALWAYS_ON
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter

    _provider = TracerProvider(
        resource=Resource.create(
            {"service.name": os.getenv("SERVICE_NAME", "sirius-api")}
        ),
        sampler=ParentBased(ALWAYS_ON),
    )
    _provider.add_span_processor(
        BatchSpanProcessor(
            OTLPSpanExporter(
                endpoint=settings.OTEL_EXPORTER_OTLP_TRACES_ENDPOINT, timeout=5
            )
        )
    )
    trace.set_tracer_provider(_provider)


def trace_fields():
    """Достать ID активного span для JSON-лога, не генерируя отдельного trace."""
    ctx = trace.get_current_span().get_span_context()
    fields = (
        {
            "trace_id": format(ctx.trace_id, "032x"),
            "span_id": format(ctx.span_id, "016x"),
        }
        if ctx.is_valid
        else {}
    )
    # Сохраняем последний активный span: при обработке 500 HTTP-span уже закрыт.
    from app.core.correlation import _context

    state = _context.get()
    if state is not None and fields:
        state.update(fields)
    return fields


def message_headers():
    """Сохранить correlation ID и W3C carrier текущего span перед коммитом outbox."""
    from app.core.correlation import correlation_id

    carrier = {}
    propagate.inject(carrier)
    if correlation_id():
        carrier["X-Correlation-ID"] = correlation_id()
    return carrier


@contextmanager
def message_span(name, headers, kind=SpanKind.CONSUMER, **attributes):
    """Продолжить удалённого родителя из AMQP/outbox, закрыть span даже при ошибке."""
    from app.core.correlation import correlation_id

    parent = propagate.extract(dict(headers or {}))
    attrs = {
        "correlation_id": correlation_id() or "",
        **{k: v for k, v in attributes.items() if v is not None},
    }
    with trace.get_tracer("sirius.observability").start_as_current_span(
        name, context=parent, kind=kind, attributes=attrs
    ) as span:
        yield span


def service_span(name):
    """Обернуть синхронный бизнес-метод span'ом внутри HTTP-операции."""

    def decorate(function):
        @wraps(function)
        def wrapper(*args, **kwargs):
            from app.core.correlation import correlation_id

            with trace.get_tracer("sirius.orders").start_as_current_span(name) as span:
                try:
                    result = function(*args, **kwargs)
                    order_id = (
                        result
                        if isinstance(result, int)
                        else getattr(result, "id", None)
                    )
                    if order_id is not None:
                        span.set_attribute("order_id", order_id)
                    return result
                finally:
                    span.set_attribute("correlation_id", correlation_id() or "")

        return wrapper

    return decorate


def flush_traces():
    """Дождаться отправки накопленных span'ов перед остановкой API/процесса."""
    if _provider is not None:
        _provider.force_flush(timeout_millis=5000)


setup_tracing()
