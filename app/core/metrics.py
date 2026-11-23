"""RED-метрики API: счётчик запросов и histogram длительности без уникальных ID."""

from prometheus_fastapi_instrumentator import Instrumentator, metrics


def instrument_metrics(app):
    """Выдать /metrics, группировать по шаблонам пути и исключить сам scrape."""
    instrumentator = Instrumentator(
        should_group_status_codes=False,
        should_ignore_untemplated=True,
        excluded_handlers=["/metrics"],
    )
    instrumentator.add(
        metrics.default(
            latency_lowr_buckets=(
                0.001,
                0.005,
                0.01,
                0.025,
                0.05,
                0.1,
                0.25,
                0.5,
                1,
                2,
                5,
            )
        )
    )
    instrumentator.instrument(app).expose(app, include_in_schema=False)
