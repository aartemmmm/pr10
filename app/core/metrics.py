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


# Эти показатели объясняют ресурсную причину роста задержек, не добавляя ID в labels.
from prometheus_client import Gauge
from app.database import engine
from app.core.redis import redis_client
pool_used = Gauge("db_pool_checked_out", "Занятые соединения PostgreSQL текущего процесса")
pool_used.set_function(lambda: engine.pool.checkedout())
pool_capacity = Gauge("db_pool_capacity", "Верхний предел соединений процесса")
pool_capacity.set_function(lambda: engine.pool.size() + engine.pool._max_overflow)
celery_backlog = Gauge("celery_default_queue_length", "Задачи, ожидающие worker в Redis default")
def queue_length():
    """Ошибка Redis не должна ломать /metrics: значение -1 явно означает недоступность."""
    try:
        return redis_client.llen("default")
    except Exception:
        return -1
celery_backlog.set_function(queue_length)
