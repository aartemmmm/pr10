"""Чтение согласованного снимка заказа одним запросом."""
from sqlalchemy import select

from app.models import Delivery, Order, User


class TrackingRepository:
    def __init__(self, db):
        self.db = db

    def get_user(self, user_id):
        return self.db.get(User, user_id)

    def snapshot(self, order_id):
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
