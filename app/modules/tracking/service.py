"""Правила доступа к отслеживанию."""
from jose import JWTError

from app.core.jwt import decode_token


class TrackingDenied(Exception):
    """Сообщить роутеру, что подписка запрещена; он закроет WebSocket с 4403."""
    pass


class TrackingService:
    """Проверки JWT, блокировки и принадлежности заказа без деталей WebSocket."""
    def __init__(self, repository):
        """Принять репозиторий для чтения пользователя и состояния заказа."""
        self.repository = repository

    def authenticate(self, token, order_id):
        """Проверить access-JWT и вернуть ID владельца, срок токена и первый снимок.

        Refresh-токен не открывает подписку. decode_token проверяет подпись
        и срок, snapshot дополнительно проверяет принадлежность заказа.
        """
        try:
            claims = decode_token(token)
            if claims.get("type") != "access":
                raise ValueError("Требуется токен доступа")
            user_id = int(claims["sub"])
            expiry = int(claims["exp"])
        except (JWTError, ValueError, KeyError, TypeError) as error:
            raise TrackingDenied("Недействительный или просроченный токен доступа") from error
        user = self.repository.get_user(user_id)
        if user is None or user.is_blocked:
            raise TrackingDenied("Пользователь недоступен")
        snapshot = self.snapshot(order_id, user_id)
        return user_id, expiry, snapshot

    def snapshot(self, order_id, user_id):
        """Прочитать состояние, повторно проверив владельца и блокировку пользователя."""
        user = self.repository.get_user(user_id)
        snapshot = self.repository.snapshot(order_id)
        if user is None or user.is_blocked or snapshot is None or snapshot["customer_id"] != user_id:
            raise TrackingDenied("Нет доступа к этому заказу")
        return snapshot
