"""Обработка событий кухни, доставки и возврата денег в практической № 7.

Порядок вызовов: run_consumer → callback → process_message → save_event →
process_kitchen / process_delivery / compensate_payment.
process_message отвечает за JSON и подтверждение RabbitMQ, save_event —
за транзакцию и защиту от повторов, три последние функции — за действия.
Связь процессов образует Saga: OrderPaid → DeliveryFailed → OrderCancelled.
"""
import asyncio
from app.core.logging import get_logger
from app.core.correlation import operation_context
from app.core.tracing import message_span, trace_fields
from opentelemetry.trace import Status, StatusCode
from uuid import UUID

from pydantic import BaseModel, Field
from sqlalchemy import exists
from sqlalchemy.dialects.postgresql import insert

from app.core.events import delivery_failed, order_cancelled
from app.core.rabbitmq import BINDINGS, declare_topology, get_connection
from app.database import SessionLocal
from app.models import Delivery, KitchenOrder, Order, OutboxEvent, ProcessedEvent, Role, User


class OrderEvent(BaseModel):
    """Общие поля события: его UUID, ID заказа и ID владельца.

    Pydantic проверяет входящие данные до изменения БД. strict=True запрещает
    подменять целочисленный ID строкой, а gt=0 требует положительное значение.
    """
    event_id: UUID
    order_id: int = Field(strict=True, gt=0)
    customer_id: int = Field(strict=True, gt=0)


class OrderPaid(OrderEvent):
    """Проверенный факт оплаты с конечной неотрицательной суммой списания."""
    amount: float = Field(ge=0, allow_inf_nan=False)


class DeliveryFailed(OrderEvent):
    """Отказ доставки: ссылка на событие оплаты и причина компенсации."""
    payment_event_id: UUID
    reason: str


class OrderCancelled(OrderEvent):
    """Факт отмены заказа с причиной, которую может обработать кухня."""
    reason: str


# По routing key выбираем схему, которой проверяется JSON сообщения.
EVENT_SCHEMAS = {
    "order.paid": OrderPaid,
    "delivery.failed": DeliveryFailed,
    "order.cancelled": OrderCancelled,
}


def process_kitchen(db, order, routing_key: str) -> str:
    """Принять оплату или отмену и вернуть понятную строку для лога кухни.

    db — сессия текущей транзакции, order — уже заблокированный заказ.
    Запись kitchen_orders создаётся или обновляется здесь; коммит выполнит
    вызывающая save_event вместе с отметкой об обработке события.
    """
    # Проверяем и событие, и актуальный заказ: поздняя оплата не возродит отмену.
    cancelled = routing_key == "order.cancelled" or order.status == "cancelled"
    statement = insert(KitchenOrder).values(
        order_id=order.id, status="cancelled" if cancelled else "pending",
    )
    if cancelled:
        # Отмена может прийти раньше оплаты: создаём отменённую запись либо
        # обновляем существующую. ON CONFLICT работает по уникальному order_id.
        statement = statement.on_conflict_do_update(
            index_elements=["order_id"], set_={"status": "cancelled"},
        )
    else:
        # Поздний OrderPaid не должен перезаписать уже полученную отмену.
        statement = statement.on_conflict_do_nothing(index_elements=["order_id"])
    db.execute(statement)
    return f"Отменён заказ {order.id}" if cancelled else f"Принят заказ {order.id}"


def process_delivery(db, order, payload: OrderPaid) -> str:
    """По OrderPaid назначить курьера либо сохранить DeliveryFailed в outbox.

    payload содержит проверенные поля оплаты. Функция меняет данные в db
    и возвращает строку для лога [Delivery]; общий коммит делает save_event.
    Отказ доставки здесь ещё не возвращает деньги — это следующий шаг Saga.
    """
    if order.status != "paid":
        return f"Заказ {order.id} уже не ожидает доставки"
    delivery = db.query(Delivery).filter_by(order_id=order.id).first()
    if delivery is not None and delivery.status != "pending":
        return f"Доставка для заказа {order.id} уже обработана"
    if delivery is None:
        delivery = Delivery(order_id=order.id)
        db.add(delivery)

    # EXISTS проверяет активную доставку для рассматриваемого пользователя.
    # ~busy ниже означает «у этого курьера нет доставки in_progress».
    busy = exists().where(Delivery.courier_id == User.id, Delivery.status == "in_progress")
    courier = (
        db.query(User).join(Role)
        .filter(Role.name == "courier", User.is_blocked.is_(False), ~busy)
        .order_by(User.id)
        # Блокируем выбранного курьера до коммита: другая транзакция пропустит
        # занятую блокировкой строку и не назначит его одновременно нашему заказу.
        .with_for_update(of=User, skip_locked=True)
        .first()
    )
    if courier is not None:
        # Здесь меняется статус доставки. Статус самого заказа остаётся paid.
        delivery.courier_id = courier.id
        delivery.status = "in_progress"
        return f"Заказ {order.id}: назначен курьер {courier.id}"

    delivery.status = "failed"
    # Сообщение об отказе сохраняется в той же транзакции, что статус failed.
    # В RabbitMQ его позднее отправит outbox_worker; получит orders-consumer.
    event = delivery_failed(order.id, order.user_id, str(payload.event_id), "Свободный курьер не найден")
    db.add(OutboxEvent(id=event["event_id"], routing_key="delivery.failed", payload=event))
    return f"Заказ {order.id}: курьер не найден, сохранён DeliveryFailed"


def compensate_payment(db, order, payload: DeliveryFailed) -> str:
    """Компенсировать оплату: вернуть сумму, отменить заказ и сохранить отмену.

    Это новая транзакция обработки DeliveryFailed, а не откат старой оплаты.
    После коммита outbox отправит OrderCancelled, чтобы кухня узнала об отмене.
    Возвращаемая строка видна в логах orders-consumer с префиксом [Orders].
    """
    # Статус под блокировкой защищает и от нового event_id для той же неудачи.
    if order.status != "paid":
        return f"Компенсация для заказа {order.id} не требуется: {order.status}"
    # Сумме из произвольного события отказа не доверяем: читаем исходную оплату
    # по payment_event_id и проверяем, что она относится к тому же заказу.
    payment = db.get(OutboxEvent, str(payload.payment_event_id))
    if payment is None or payment.routing_key != "order.paid":
        raise ValueError("Исходное событие оплаты не найдено")
    paid = OrderPaid.model_validate(payment.payload)
    if paid.order_id != order.id or paid.customer_id != order.user_id:
        raise ValueError("Событие оплаты относится к другому заказу")
    # Блокировка пользователя предотвращает потерю параллельного изменения баланса.
    # populate_existing перечитывает данные, даже если объект уже был в сессии.
    user = db.query(User).filter_by(id=order.user_id).populate_existing().with_for_update().one()
    user.balance += paid.amount
    order.status = "cancelled"
    # Баланс, отмена, новое событие и отметка processed_events фиксируются вместе.
    event = order_cancelled(order.id, order.user_id, payload.reason)
    db.add(OutboxEvent(id=event["event_id"], routing_key="order.cancelled", payload=event))
    return f"Заказ {order.id} отменён, возврат {paid.amount} пользователю {user.id}"


def save_event(payload: OrderEvent, consumer: str, routing_key: str) -> str | None:
    """Обработать событие одной транзакцией с защитой от повторного результата.

    consumer — kitchen, delivery или orders; routing_key — тип события.
    Вернуть строку результата либо None, если этот consumer уже обработал event_id.
    Ошибка внутри with откатывает и бизнес-изменения, и новую отметку повтора.
    """
    with SessionLocal.begin() as db:
        # PK (consumer, id) защищает и от двух одновременных копий события.
        event_id = db.execute(
            insert(ProcessedEvent)
            .values(consumer=consumer, id=str(payload.event_id))
            .on_conflict_do_nothing()
            .returning(ProcessedEvent.id)
        ).scalar_one_or_none()
        if event_id is None:
            # Та же оплата имеет отдельную отметку у кухни и у доставки.
            # Повтор для одного из них не запрещает первичную обработку другому.
            return None
        # Все шаги для одного заказа последовательно работают с его строкой.
        # Это важно для однократной компенсации и проверки актуального статуса.
        order = db.query(Order).filter_by(id=payload.order_id).with_for_update().first()
        if order is None or order.user_id != payload.customer_id:
            raise ValueError("В событии указан неизвестный заказ или неверный владелец")
        if consumer == "kitchen":
            result = process_kitchen(db, order, routing_key)
        elif consumer == "delivery":
            result = process_delivery(db, order, payload)
        else:
            result = compensate_payment(db, order, payload)
    # До возврата из функции with уже выполнил commit. Теперь можно подтверждать
    # RabbitMQ обработку; при падении до ACK повтор будет распознан по отметке.
    return result


async def process_message(message, consumer: str) -> None:
    """Принять одно сообщение RabbitMQ, проверить его и подтвердить результат.

    Успешный выход из message.process отправляет ACK. Исключение внутри него
    отклоняет сообщение без requeue, а настройки очереди переводят его в DLQ.
    Наружный except выводит причину и позволяет процессу принимать другие события.
    """
    headers=dict(message.headers or {})
    cid=headers.get("X-Correlation-ID") or "legacy-"+str(message.message_id or "unknown")
    with operation_context(cid), message_span(consumer+".consume",headers,queue=consumer+"_queue",routing_key=message.routing_key) as span:
        try:
            async with message.process(requeue=False):
                if message.routing_key not in BINDINGS[consumer]:
                    raise ValueError("Неподходящий тип события для consumer")
                payload=EVENT_SCHEMAS[message.routing_key].model_validate_json(message.body)
                span.set_attribute("order_id",payload.order_id)
                span.set_attribute("event_id",str(payload.event_id))
                result=save_event(payload,consumer,message.routing_key)
                get_logger().info("event_duplicate" if result is None else consumer+"_order_received",
                    order_id=payload.order_id,user_id=payload.customer_id,event_id=str(payload.event_id),
                    routing_key=message.routing_key,result=result or "Повтор пропущен")
        except Exception as error:
            # message.process уже отклонил ошибку в DLQ. span помечаем вручную,
            # потому что исключение не должно останавливать весь consumer.
            span.record_exception(error)
            span.set_status(Status(StatusCode.ERROR))
            get_logger().exception("consumer_failed",consumer=consumer,error_type=type(error).__name__)


async def run_consumer(consumer: str) -> None:
    """Подключить один обработчик к его очереди и оставить процесс работающим.

    Например, consumer='kitchen' читает kitchen_queue. Эту общую функцию
    запускают отдельные Docker-сервисы кухни, доставки и компенсации оплаты.
    """
    connection = await get_connection()
    async with connection:
        channel = await connection.channel()
        # Не выдавать этому потребителю более 10 ещё не подтверждённых сообщений.
        await channel.set_qos(prefetch_count=10)
        await declare_topology(channel)
        queue = await channel.get_queue(f"{consumer}_queue")

        async def callback(message):
            """Передать доставленное RabbitMQ сообщение общему обработчику."""
            await process_message(message, consumer)

        await queue.consume(callback)
        get_logger().info("consumer_started",consumer=consumer,routing_keys=list(BINDINGS[consumer]))
        # Незавершённый Future удерживает процесс: сообщения приходят в callback.
        await asyncio.Future()
