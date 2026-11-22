"""Версии и уведомления после коммита во всех процессах приложения."""
import json
from datetime import datetime

import redis
from sqlalchemy import event, update
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.practice_logging import practice_logger

logger = practice_logger("publisher")
publisher = redis.Redis.from_url(
    settings.REDIS_URL, socket_connect_timeout=1, socket_timeout=1,
)


def install_order_updates():
    """Подключить обработчики сессии SQLAlchemy во всех процессах проекта.

    models.py вызывает эту функцию при импорте моделей. Поэтому изменения
    из FastAPI, gRPC и RabbitMQ-потребителей проходят через один механизм:
    собрать ID → увеличить версию в транзакции → после commit уведомить Redis.
    Прямой SQL вне этих ORM-сессий такие уведомления не создаёт.
    """
    from app.models import Delivery, Order
    from app.modules.tracking.repository import TrackingRepository

    @event.listens_for(Session, "before_flush")
    def collect(session, flush_context, instances):
        """Перед записью ORM собрать заказы, у которых изменились они или доставка."""
        changed = session.info.setdefault("tracking_ids", set())
        for obj in session.new | session.dirty:
            if isinstance(obj, Order):
                if obj.id is not None:
                    changed.add(obj.id)
            elif isinstance(obj, Delivery) and obj.order_id is not None:
                changed.add(obj.order_id)
        # Новым заказам ID присваивается только при выполнении INSERT.
        session.info["tracking_new"] = [obj for obj in session.new if isinstance(obj, Order)]

    @event.listens_for(Session, "after_flush_postexec")
    def snapshots(session, flush_context):
        """После записи получить ID новых заказов, увеличить версии и собрать снимки.

        Снимок — текущие статусы заказа и его последней доставки. Пока он лежит
        только в session.info: публикация до успешного commit была бы преждевременной.
        """
        ids = session.info.pop("tracking_ids", set())
        ids.update(obj.id for obj in session.info.pop("tracking_new", []))
        pending = session.info.setdefault("tracking_pending", {})
        for order_id in sorted(ids):
            session.execute(
                update(Order).where(Order.id == order_id)
                .values(version=Order.version + 1, updated_at=datetime.utcnow())
                .execution_options(synchronize_session=False)
            )
            pending[order_id] = TrackingRepository(session).snapshot(order_id)

    @event.listens_for(Session, "after_commit")
    def publish(session):
        """После фиксации транзакции отправить снимки в канал order_updates.

        Redis Pub/Sub не хранит историю. Если публикация потеряется при сбое,
        уже сохранённый заказ остаётся в БД; переподключение восстановит его снимок.
        """
        for snapshot in session.info.pop("tracking_pending", {}).values():
            try:
                publisher.publish("order_updates", json.dumps(snapshot))
                logger.info("Обновление заказа %s, версия %s опубликовано", snapshot["order_id"], snapshot["version"])
            except redis.RedisError:
                # Статус уже сохранён. Получатели восстановят снимок после переподключения.
                logger.warning("Redis недоступен для заказа %s, версия %s", snapshot["order_id"], snapshot["version"])

    @event.listens_for(Session, "after_rollback")
    def clear(session):
        """При откате убрать подготовленные уведомления: изменений в БД не осталось."""
        for key in ("tracking_ids", "tracking_new", "tracking_pending"):
            session.info.pop(key, None)
