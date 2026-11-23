"""Отдельный процесс доставки событий из PostgreSQL в RabbitMQ.

Оплата и шаги Saga записывают события в таблицу outbox в своей транзакции.
Этот процесс выбирает записи с published=False и публикует их. Его сообщения
видны в docker compose logs outbox как JSON-события.
"""

import asyncio

from app.core.rabbitmq import publish_event
from app.core.logging import get_logger
from app.core.correlation import operation_context
from app.core.tracing import message_span, message_headers
from opentelemetry.trace import SpanKind
from app.database import SessionLocal
from app.models import OutboxEvent


async def publish_next() -> bool:
    """Продолжить trace из БД, опубликовать событие, затем сохранить подтверждение.

    В HTTP-запросе родительский span уже мог закончиться. extract использует
    сохранённый traceparent, поэтому producer и кухня остаются в том же trace.
    """
    with SessionLocal.begin() as db:
        event = (
            db.query(OutboxEvent)
            .filter_by(published=False)
            .order_by(OutboxEvent.created_at, OutboxEvent.id)
            .with_for_update(skip_locked=True)
            .first()
        )
        if event is None:
            return False
        headers = event.headers or {}
        cid = headers.get("X-Correlation-ID") or "legacy-" + event.id
        with operation_context(cid), message_span(
            "RabbitMQ.publish",
            headers,
            kind=SpanKind.PRODUCER,
            order_id=event.payload["order_id"],
            event_id=event.id,
            routing_key=event.routing_key,
        ):
            await asyncio.wait_for(
                publish_event(
                    event.routing_key, event.payload, headers=message_headers()
                ),
                timeout=15,
            )
            event.published = True
            # После commit ORM-атрибуты истекают. Копируем поля до закрытия
            # транзакции, чтобы лог не инициировал новый SELECT из старого with.
            fields = {
                "order_id": event.payload["order_id"],
                "event_id": event.id,
                "routing_key": event.routing_key,
            }
            db.commit()
            get_logger().info("event_published", **fields)
    return True


async def main() -> None:
    """Постоянно отправлять ожидающие события, переживая ошибки публикации.

    После успешной отправки сразу берём следующую запись. Если таблица пуста
    или возникла ошибка, ждём 2 секунды, чтобы не опрашивать БД непрерывно.
    """
    get_logger().info("outbox_started")
    while True:
        try:
            if await publish_next():
                continue
        except Exception as error:
            get_logger().exception(
                "outbox_publish_failed", error_type=type(error).__name__
            )
        await asyncio.sleep(2)


if __name__ == "__main__":
    # Точка входа команды python -m app.workers.outbox_worker в Compose.
    asyncio.run(main())
