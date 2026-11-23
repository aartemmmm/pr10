"""
Инфраструктурный слой модуля заказов.
Здесь находятся реализации хранения: PostgreSQL и память процесса.
Сервис задаёт сценарий, а репозиторий управляет чтением, блокировками и коммитом.
Проверки оплаты повторяются под блокировкой БД, чтобы параллельные запросы
не списали деньги дважды после предварительной проверки в сервисе.
"""
from abc import ABC, abstractmethod
from datetime import date, datetime
from uuid import uuid4
from app.core.correlation import correlation_id, bind_order
from app.core.logging import get_logger

from sqlalchemy import func
from sqlalchemy.orm import Session

from app import memory_db
from app.core.config import settings
from app.core.events import order_paid
from app.models import Order, User, MenuItem, OutboxEvent


class OrderRepository(ABC):
    """
    Абстрактный интерфейс репозитория заказов.
    Сервис зависит только от него и не знает, какая реализация ему передана.
    """

    @abstractmethod
    def get_user_by_id(self, user_id: int):
        """Найти пользователя по id. Если нет - вернуть None."""

    @abstractmethod
    def get_menu_item_by_id(self, item_id: int):
        """Найти блюдо по id. Если нет - вернуть None."""

    @abstractmethod
    def save_order(self, user_id: int, item_id: int, quantity: int, status: str) -> int:
        """Сохранить новый заказ и вернуть его id."""

    @abstractmethod
    def update_user_balance(self, user, new_balance: float) -> None:
        """Сохранить новый баланс пользователя."""

    @abstractmethod
    def get_order_by_id(self, order_id: int):
        """Найти заказ по id. Если нет - вернуть None."""

    @abstractmethod
    def get_orders_by_status(self, status: str) -> list:
        """Все заказы с указанным статусом."""

    @abstractmethod
    def update_order(self, order) -> None:
        """Сохранить изменения заказа."""

    @abstractmethod
    def count_orders_by_day(self, day: date) -> int:
        """Сколько заказов создано в этот день."""

    @abstractmethod
    def pay_order(self, order, amount: float) -> None:
        """Оплатить существующий заказ и сохранить событие одной транзакцией."""


class PostgresOrderRepository(OrderRepository):
    """Реализация для PostgreSQL через SQLAlchemy ORM."""

    def __init__(self, db: Session):
        """Принять сессию БД, которую передал API-слой для текущего запроса."""
        self.db = db

    def get_user_by_id(self, user_id: int):
        """Прочитать пользователя; вернуть None, если указанного ID нет в БД."""
        return self.db.query(User).filter(User.id == user_id).first()

    def get_menu_item_by_id(self, item_id: int):
        """Прочитать блюдо, чтобы сервис проверил доступность и рассчитал сумму."""
        return self.db.query(MenuItem).filter(MenuItem.id == item_id).first()

    def save_order(self, user_id: int, item_id: int, quantity: int, status: str) -> int:
        """Создать заказ, зафиксировать его в PostgreSQL и вернуть присвоенный ID.

        При обычном создании status='processing': деньги ещё не списываются,
        событие OrderPaid появится только после отдельного запроса оплаты.
        """
        new_order = Order(
            user_id=user_id,
            item_id=item_id,
            quantity=quantity,
            status=status,
            correlation_id=correlation_id() or str(uuid4()),
        )
        self.db.add(new_order)
        self.db.commit()
        # После INSERT перечитываем объект, включая сгенерированный базой ID.
        self.db.refresh(new_order)
        bind_order(new_order)
        get_logger().info("order_created",order_id=new_order.id,user_id=user_id,status=status)
        return new_order.id

    def update_user_balance(self, user, new_balance: float) -> None:
        """Сохранить отдельное изменение баланса. Оплата ниже имеет свой общий коммит."""
        user.balance = new_balance
        self.db.add(user)
        self.db.commit()

    def get_order_by_id(self, order_id: int):
        """Найти заказ для проверки владельца и допустимости операции в сервисе."""
        return self.db.query(Order).filter(Order.id == order_id).first()

    def get_orders_by_status(self, status: str) -> list:
        """Вернуть заказы заданного статуса по ID; используется для просмотра кухни."""
        return self.db.query(Order).filter(Order.status == status).order_by(Order.id).all()

    def update_order(self, order) -> None:
        """Сохранить статус под блокировкой, проверив возможность ручной отмены."""
        status = order.status
        # Не отправляем новый статус раньше повторного чтения строки из БД:
        # за время запроса другой процесс мог уже оплатить этот заказ.
        with self.db.no_autoflush:
            stored = self.db.query(Order).filter_by(id=order.id).populate_existing().with_for_update().one()
        if status == "cancelled" and stored.status != "processing":
            raise ValueError("Отменить можно только неоплаченный заказ")
        bind_order(stored)
        stored.status = status
        self.db.commit()

    def count_orders_by_day(self, day: date) -> int:
        """Посчитать заказы выбранной даты для фоновой задачи статистики."""
        # SELECT count(*) FROM orders WHERE date(created_at) = :day
        return self.db.query(Order).filter(func.date(Order.created_at) == day).count()

    def pay_order(self, order, amount: float) -> None:
        """Атомарно сохранить списание, статус paid и событие в таблице outbox.

        Атомарно означает «всё вместе либо ничего»: до commit данные принадлежат
        одной транзакции. Сеть RabbitMQ здесь не используется — событие заберёт
        outbox_worker после коммита. amount уже рассчитан сервисом заказа.
        """
        # Повторная оплата, в том числе одновременная, не списывает деньги снова.
        # populate_existing перечитывает актуальный статус, FOR UPDATE удерживает
        # заказ до коммита. Второй запрос дождётся первого и увидит paid.
        order = self.db.query(Order).filter_by(id=order.id).populate_existing().with_for_update().one()
        bind_order(order)
        if order.status == "paid":
            return
        if order.status != "processing":
            raise ValueError("Этот заказ нельзя оплатить")
        # Блокируем и баланс: одновременно могут оплачиваться разные заказы
        # одного студента. Проверка остатка должна учитывать уже сохранённые оплаты.
        user = self.db.query(User).filter_by(id=order.user_id).populate_existing().with_for_update().one()
        if user.balance < amount:
            raise ValueError("Недостаточно средств на балансе студента")
        user.balance -= amount
        order.status = "paid"
        # flush отправляет изменения в БД внутри текущей транзакции.
        # В отличие от commit он ещё не фиксирует их окончательно.
        self.db.flush()
        payload = order_paid(order.id, order.user_id, amount)
        self.db.add(OutboxEvent(id=payload["event_id"], routing_key="order.paid", payload=payload))
        # Ни списание, ни заказ не фиксируются отдельно от события.
        self.db.commit()
        get_logger().info("order_paid",order_id=order.id,user_id=order.user_id,amount=amount,event_id=payload["event_id"])


class InMemoryOrderRepository(OrderRepository):
    """Учебная реализация в памяти процесса, применяемая в тестах сервисов.

    Демонстрация RabbitMQ/outbox использует PostgresOrderRepository. Здесь нет
    таблиц PostgreSQL, транзакций и передачи событий между процессами.
    """

    def get_user_by_id(self, user_id: int):
        """Найти пользователя в словаре вместо SQL-запроса."""
        return memory_db.users.get(user_id)

    def get_menu_item_by_id(self, item_id: int):
        """Найти блюдо в учебном хранилище памяти."""
        return memory_db.menu_items.get(item_id)

    def save_order(self, user_id: int, item_id: int, quantity: int, status: str) -> int:
        """Создать запись заказа в словаре и вернуть локальный ID."""
        order_id = len(memory_db.orders) + 1
        memory_db.orders[order_id] = memory_db.OrderRecord(
            id=order_id,
            user_id=user_id,
            item_id=item_id,
            quantity=quantity,
            status=status,
            created_at=datetime.now(),
        )
        return order_id

    def update_user_balance(self, user, new_balance: float) -> None:
        """Заменить баланс объекта в памяти, без коммита БД."""
        memory_db.users[user.id].balance = new_balance

    def get_order_by_id(self, order_id: int):
        """Найти заказ в словаре или вернуть None."""
        return memory_db.orders.get(order_id)

    def get_orders_by_status(self, status: str) -> list:
        """Отфильтровать заказы в памяти по указанному статусу."""
        return [order for order in memory_db.orders.values() if order.status == status]

    def update_order(self, order) -> None:
        """Сохранить изменённый объект по его ключу в словаре."""
        memory_db.orders[order.id] = order

    def count_orders_by_day(self, day: date) -> int:
        """Посчитать записи с временем создания, попадающим на выбранную дату."""
        return len([
            order for order in memory_db.orders.values()
            if order.created_at and order.created_at.date() == day
        ])

    def pay_order(self, order, amount: float) -> None:
        """Выполнить упрощённую оплату в памяти для проверки бизнес-сервиса.

        Повторы и владельца предварительно проверяет OrderService. Надёжная
        оплата под блокировками с outbox реализована в PostgreSQL-варианте выше.
        """
        user = self.get_user_by_id(order.user_id)
        if user.balance < amount:
            raise ValueError("Недостаточно средств на балансе студента")
        self.update_user_balance(user, user.balance - amount)
        order.status = "paid"
        self.update_order(order)


def get_order_repository(db: Session) -> OrderRepository:
    """
    Выбор реализации репозитория по настройке REPOSITORY.
    Хранилище меняется здесь, а service.py и router.py остаются как есть.
    """
    if settings.REPOSITORY == "memory":
        return InMemoryOrderRepository()
    return PostgresOrderRepository(db)
