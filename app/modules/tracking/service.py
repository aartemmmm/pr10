"""Правила доступа к отслеживанию."""
from jose import JWTError

from app.core.jwt import decode_token


class TrackingDenied(Exception):
    pass


class TrackingService:
    def __init__(self, repository):
        self.repository = repository

    def authenticate(self, token, order_id):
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
        user = self.repository.get_user(user_id)
        snapshot = self.repository.snapshot(order_id)
        if user is None or user.is_blocked or snapshot is None or snapshot["customer_id"] != user_id:
            raise TrackingDenied("Нет доступа к этому заказу")
        return snapshot
