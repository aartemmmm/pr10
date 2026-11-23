"""
Определение ORM-моделей предметной области «Сириус.Еда».
"""
from datetime import datetime

from sqlalchemy import Column, Integer, String, Float, Boolean, ForeignKey, DateTime, JSON, func
from sqlalchemy.orm import relationship
from app.database import Base


class User(Base):
    """Пользователь системы."""
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    email = Column(String, unique=True, nullable=False)
    phone = Column(String, nullable=True)
    balance = Column(Float, default=0.0)
    is_blocked = Column(Boolean, default=False)
    # Хеш пароля (bcrypt). Сам пароль нигде не хранится.
    password_hash = Column(String, nullable=False)
    # Ссылка на роль.
    role_id = Column(Integer, ForeignKey("roles.id"), nullable=False)

    role = relationship("Role")


class Role(Base):
    """Роль пользователя: student, cook, courier, admin."""
    __tablename__ = "roles"

    id = Column(Integer, primary_key=True)
    name = Column(String(50), unique=True, nullable=False)


class RefreshToken(Base):
    """Refresh-токен для обновления access-токена."""
    __tablename__ = "refresh_tokens"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"))
    # Храним хеш токена, а не сам токен — на случай утечки БД.
    token_hash = Column(String, unique=True, nullable=False)
    expires_at = Column(DateTime, nullable=False)
    is_revoked = Column(Boolean, default=False)


class Category(Base):
    """Категория меню: супы, горячее, напитки и т.д."""
    __tablename__ = "categories"

    id = Column(Integer, primary_key=True)
    name = Column(String(50), unique=True, nullable=False)


class MenuItem(Base):
    __tablename__ = "menu_items"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False)
    description = Column(String, nullable=False, default="", server_default="")
    updated_at = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow, server_default=func.now())
    price = Column(Float, nullable=False)
    is_available = Column(Boolean, default=True)
    # Категория необязательна: у блюд, созданных до lab4, её нет.
    category_id = Column(Integer, ForeignKey("categories.id"), nullable=True)


class Order(Base):
    __tablename__ = "orders"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"))
    item_id = Column(Integer, ForeignKey("menu_items.id"))
    quantity = Column(Integer, nullable=False)
    status = Column(String, default="processing")
    # Время создания (lab5, для статистики). Ставит SQLAlchemy при INSERT.
    # У заказов, созданных до lab5, его нет.
    created_at = Column(DateTime, default=datetime.now, nullable=True)

    # Один бизнес-ID сохраняется между созданием, оплатой и компенсацией.
    correlation_id = Column(String(128), nullable=True)
    version = Column(Integer, nullable=False, default=0, server_default="0")
    updated_at = Column(DateTime, nullable=False, default=datetime.utcnow, server_default=func.now())

    user = relationship("User")
    item = relationship("MenuItem")


class Delivery(Base):
    __tablename__ = "deliveries"

    id = Column(Integer, primary_key=True, index=True)
    order_id = Column(Integer, ForeignKey("orders.id"))
    courier_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    status = Column(String, default="pending")

    order = relationship("Order")
    courier = relationship("User")


class KitchenOrder(Base):
    """Результат получения событий кухней: pending после оплаты, cancelled после отмены.

    Это отдельная запись кухни, а не статус самого заказа из таблицы orders.
    Уникальный order_id не позволяет завести две кухонные записи одного заказа.
    """
    __tablename__ = "kitchen_orders"

    id = Column(Integer, primary_key=True)
    order_id = Column(Integer, ForeignKey("orders.id"), unique=True, nullable=False)
    status = Column(String, default="pending", nullable=False)


class ProcessedEvent(Base):
    """Отметки успешно обработанных событий для идемпотентности потребителей.

    Пара (consumer, id) — составной первичный ключ. Одно событие оплаты может
    быть отмечено и кухней, и доставкой, но дважды одним consumer — уже нет.
    Отметка сохраняется одной транзакцией с результатом обработки.
    """
    __tablename__ = "processed_events"

    consumer = Column(String(50), primary_key=True)
    id = Column(String(36), primary_key=True)


class OutboxEvent(Base):
    """Событие для отправки брокеру, сохранённое вместе с оплатой или шагом Saga.

    Таблица принадлежит PostgreSQL. Одноимённый Docker-сервис outbox читает её
    и отправляет записи в RabbitMQ; это две части механизма Transactional Outbox.
    """
    __tablename__ = "outbox"

    # ID совпадает с event_id внутри события и сохраняется при повторе отправки.
    id = Column(String(36), primary_key=True)
    # По этому ключу обменник выбирает очереди: например order.paid.
    routing_key = Column(String(100), nullable=False)
    # Полное тело события: именно этот JSON копируется в RabbitMQ при проверке повтора.
    payload = Column(JSON, nullable=False)
    # Заголовки переживают рестарт издателя и сохраняют родителя будущего span.
    headers = Column(JSON, nullable=False, default=dict, server_default="{}")
    created_at = Column(DateTime, default=datetime.now, nullable=False)
    # True означает подтверждённую отправку брокеру, а не завершение всех consumers.
    published = Column(Boolean, default=False, nullable=False, index=True)


from app.core.order_updates import install_order_updates

install_order_updates()


from app.core.observability_events import install_outbox_context
install_outbox_context()
