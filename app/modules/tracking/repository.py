"""Чтение согласованного снимка заказа одним запросом."""
from sqlalchemy import select

from app.models import Delivery, Order, User


class TrackingRepository:
    """Читать пользователя и согласованные поля заказа с его последней доставкой."""
    def __init__(self, db):
        """Использовать сессию текущего короткого обращения к БД."""
        self.db = db

    def get_user(self, user_id):
        """Найти пользователя для проверки существования и блокировки."""
        return self.db.get(User, user_id)

    def snapshot(self, order_id):
        """Вернуть словарь текущего состояния либо None, если заказа нет.

        Подзапрос выбирает последнюю доставку. LEFT JOIN сохраняет заказ
        в ответе и до назначения: delivery_id и delivery_status будут null.
        Один SELECT читает статусы и версию из одного снимка запроса к БД.
        """
        latest = select(Delivery.id).where(Delivery.order_id == Order.id).order_by(
            Delivery.id.desc()
        ).limit(1).correlate(Order).scalar_subquery()
        row = self.db.execute(
            select(
                Order.id.label("order_id"), Order.user_id.label("customer_id"),
                Order.status.label("status"), Order.version, Order.updated_at,
                Delivery.id.label("delivery_id"), Delivery.status.label("delivery_status"),
            ).outerjoin(Delivery, Delivery.id == latest).where(Order.id == order_id)
        ).mappings().first()
        if row is None:
            return None
        result = dict(row)
        result["updated_at"] = row["updated_at"].isoformat() + "Z"
        return result
