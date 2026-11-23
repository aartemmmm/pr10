"""Обменники, очереди и отправка событий в RabbitMQ.

Топология — это схема связей: обменник → привязки по ключам → очереди.
Оплата идёт кухне и доставке, отказ доставки — обработчику возврата,
а отмена заказа — кухне. Здесь настраивается транспорт, бизнес-действия
выполняются в app/workers/consumer.py.
"""
import json

import aio_pika
from aio_pika import DeliveryMode, ExchangeType, Message

from app.core.config import settings

EXCHANGE_NAME = "sirius_events"
DLX_NAME = "dlx_exchange"
# Ключ словаря — имя обработчика и основа имени его очереди.
# Значения — routing key событий, на которые этот обработчик подписан.
BINDINGS = {
    "kitchen": ("order.paid", "order.cancelled"),
    "delivery": ("order.paid",),
    "orders": ("delivery.failed",),
}


async def get_connection():
    """Открыть соединение потребителя с автоматическим восстановлением обрыва.

    Адрес и учётные данные берутся из настроек. timeout ограничивает ожидание
    подключения; восстановлением уже установленного соединения занимается aio_pika.
    """
    return await aio_pika.connect_robust(settings.RABBITMQ_URL, timeout=5)


async def declare_topology(channel):
    """Объявить обменники, рабочие очереди и очереди ошибок; вернуть sirius_events.

    channel — канал обмена сообщениями внутри соединения RabbitMQ.
    Повторное объявление с теми же параметрами использует существующие объекты.
    durable=True сохраняет объявления при перезапуске брокера с его данными.
    """
    # TOPIC направляет сообщения по routing key и привязкам очередей.
    exchange = await channel.declare_exchange(EXCHANGE_NAME, ExchangeType.TOPIC, durable=True)
    # DIRECT сопоставляет точный ключ: kitchen.dlq, delivery.dlq или orders.dlq.
    dlx = await channel.declare_exchange(DLX_NAME, ExchangeType.DIRECT, durable=True)
    for name, routing_keys in BINDINGS.items():
        # Сначала готовим место для ошибок, например kitchen_dlq.
        dlq = await channel.declare_queue(f"{name}_dlq", durable=True)
        await dlq.bind(dlx, routing_key=f"{name}.dlq")
        # При reject/nack с requeue=False брокер отправит сообщение через DLX
        # в очередь ошибок. Это правило перенаправления, а не цикл повторов.
        queue = await channel.declare_queue(
            f"{name}_queue",
            durable=True,
            arguments={
                "x-dead-letter-exchange": DLX_NAME,
                "x-dead-letter-routing-key": f"{name}.dlq",
            },
        )
        for routing_key in routing_keys:
            # У order.paid две привязки: каждая очередь получает свою копию.
            await queue.bind(exchange, routing_key=routing_key)
    return exchange


async def publish_event(routing_key: str, payload: dict, headers: dict | None = None) -> None:
    """Отправить сохранённое событие и дождаться подтверждения от брокера.

    routing_key выбирает маршрут, например order.paid; payload — словарь
    события с event_id. Ошибка выходит к outbox_worker: он не пометит запись
    отправленной и сможет повторить попытку с тем же содержимым.
    Подтверждение брокера означает приём публикации, а не завершение consumer.
    """
    # Одноразовое подключение: при сбое outbox повторит отправку позже.
    connection = await aio_pika.connect(settings.RABBITMQ_URL, timeout=5)
    async with connection:
        # publisher_confirms ждёт ответ брокера. on_return_raises позволяет
        # получить ошибку, если обязательное сообщение не нашло ни одной очереди.
        channel = await connection.channel(publisher_confirms=True, on_return_raises=True)
        # Очереди существуют до первой публикации, даже если consumer ещё не запущен.
        exchange = await declare_topology(channel)
        await exchange.publish(
            Message(
                # RabbitMQ передаёт байты: сначала словарь превращаем в JSON,
                # затем кодируем в UTF-8; русские символы остаются читаемыми.
                body=json.dumps(payload, ensure_ascii=False).encode(),
                content_type="application/json",
                message_id=payload["event_id"],
                headers=headers or {},
                # В сочетании с durable-очередью сообщение предназначено
                # для сохранения брокером, а не только для хранения в памяти.
                delivery_mode=DeliveryMode.PERSISTENT,
            ),
            routing_key=routing_key,
            # Если маршрута нет, сообщение должно вернуться издателю с ошибкой.
            mandatory=True,
            timeout=5,
        )
