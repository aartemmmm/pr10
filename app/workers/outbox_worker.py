"""Отдельный процесс доставки событий из PostgreSQL в RabbitMQ.

Оплата и шаги Saga записывают события в таблицу outbox в своей транзакции.
Этот процесс выбирает записи с published=False и публикует их. Его сообщения
видны в docker compose logs outbox с префиксом [Outbox].
"""
import asyncio

from app.core.rabbitmq import publish_event
from app.database import SessionLocal
from app.models import OutboxEvent


async def publish_next() -> bool:
    """Отправить одно ожидающее событие; True — отправлено, False — записей нет.

    Транзакция удерживает выбранную запись до завершения отправки и изменения
    published. Если отправка или коммит завершатся ошибкой, исключение выйдет
    наружу, а транзакция откатится: запись останется доступна для повтора.
    Если брокер принял сообщение, но флаг сохранить не успели, повтор возможен:
    поэтому consumer проверяет прежний event_id в processed_events.
    """
    with SessionLocal.begin() as db:
        event = (
            db.query(OutboxEvent)
            .filter_by(published=False)
            # Начинаем с более старых событий; id уточняет порядок при равном времени.
            .order_by(OutboxEvent.created_at, OutboxEvent.id)
            # Другой outbox-процесс пропустит уже заблокированную нами запись.
            .with_for_update(skip_locked=True)
            .first()
        )
        if event is None:
            return False
        # На всю функцию отправки, включая подключение и объявления, даём 15 с.
        await asyncio.wait_for(publish_event(event.routing_key, event.payload), timeout=15)
        # Флаг меняется после подтверждения брокера. Он не означает, что кухня
        # и доставка уже завершили обработку: это видно в их логах и таблицах.
        event.published = True
        order_id = event.payload["order_id"]
        routing_key = event.routing_key
    # Выход из with фиксирует транзакцию; flush=True сразу показывает строку в Docker.
    print(f"[Outbox] Опубликовано {routing_key}: order_id={order_id}", flush=True)
    return True


async def main() -> None:
    """Постоянно отправлять ожидающие события, переживая ошибки публикации.

    После успешной отправки сразу берём следующую запись. Если таблица пуста
    или возникла ошибка, ждём 2 секунды, чтобы не опрашивать БД непрерывно.
    """
    print("[Outbox] Ждём неопубликованные события...", flush=True)
    while True:
        try:
            if await publish_next():
                continue
        except Exception as error:
            print(f"[Outbox] Отправка не удалась, повторим позже: {error}", flush=True)
        await asyncio.sleep(2)


if __name__ == "__main__":
    # Точка входа команды python -m app.workers.outbox_worker в Compose.
    asyncio.run(main())
