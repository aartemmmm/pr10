"""Формирование содержимого событий: факт оплаты, отказ доставки и отмена.

Эти функции только возвращают словарь. Вызывающий код сохраняет его в outbox,
а отдельный процесс outbox_worker позднее отправляет словарь в RabbitMQ.
Для нового факта создаётся новый event_id; при повторной отправке сохранённого
события используется его прежний event_id, чтобы потребители узнали дубликат.
"""
from uuid import uuid4


def order_paid(order_id: int, customer_id: int, amount: float) -> dict:
    """Собрать OrderPaid: какой заказ, кто оплатил и сколько денег списано.

    amount сохраняется в событии, чтобы при компенсации вернуть исходную сумму,
    даже если после оплаты цена блюда в меню изменится.
    """
    return {
        "event_id": str(uuid4()),
        "order_id": order_id,
        "customer_id": customer_id,
        "amount": amount,
        "total": amount,
        "currency": "RUB",
    }


def delivery_failed(order_id: int, customer_id: int, payment_event_id: str, reason: str) -> dict:
    """Собрать DeliveryFailed, когда доставка не нашла свободного курьера.

    payment_event_id ссылается на исходный OrderPaid в outbox: обработчик
    компенсации проверит эту связь и возьмёт из оплаты сумму возврата.
    """
    return {
        "event_id": str(uuid4()),
        "order_id": order_id,
        "customer_id": customer_id,
        "payment_event_id": payment_event_id,
        "reason": reason,
    }


def order_cancelled(order_id: int, customer_id: int, reason: str) -> dict:
    """Собрать OrderCancelled для сохранения вместе с компенсацией заказа.

    Событие сообщает кухне об отмене. Возврат денег выполняет обработчик
    заказов; кухня по этому событию меняет только собственную запись.
    """
    return {
        "event_id": str(uuid4()),
        "order_id": order_id,
        "customer_id": customer_id,
        "reason": reason,
    }
