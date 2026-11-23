"""Сохранение контекста каждого нового события в общей транзакции outbox."""

from sqlalchemy import event
from sqlalchemy.orm import Session
from app.core.tracing import message_headers


def install_outbox_context():
    """Зарегистрировать обработчик ORM для всех точек записи события, включая Saga."""
    from app.models import OutboxEvent

    @event.listens_for(Session, "before_flush")
    def attach_headers(session, flush_context, instances):
        """Не отправлять событие: только сохранить carrier вместе с его payload."""
        for obj in session.new:
            if isinstance(obj, OutboxEvent):
                obj.headers = {**message_headers(), **(obj.headers or {})}
