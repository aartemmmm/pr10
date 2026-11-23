"""
Слой бизнес-логики модуля заказов.
Здесь нет импортов fastapi и sqlalchemy: сервис не знает ни про HTTP, ни про БД.
"""
from app.core.correlation import bind_order
from app.core.tracing import service_span
from app.exceptions import NotFoundError, AccessDeniedError
from app.modules.orders.repository import OrderRepository
from app.tasks.orders import generate_order_pdf, send_order_email, send_order_sms


class OrderService:
    """Бизнес-правила оформления, просмотра и отмены заказов."""

    def __init__(self, repository: OrderRepository):
        """Подключить выбранное хранилище, через которое сервис читает и меняет заказы."""
        # Инверсия зависимостей: репозиторий передают снаружи через конструктор,
        # сервису всё равно, PostgreSQL это или память.
        self.repository = repository

    @service_span("OrderService.create_order")
    def create_order(self, user_id: int, item_id: int, quantity: int) -> int:
        """
        Сценарий оформления заказа. Возвращает id созданного заказа.
        NotFoundError - нет пользователя или блюда,
        ValueError - нарушено бизнес-правило.

        Создаёт processing без списания денег и ставит PDF/email/SMS в Celery.
        Оплата и событие для кухни/доставки выполняются отдельно в pay_order.
        """
        user = self.repository.get_user_by_id(user_id)
        if not user:
            raise NotFoundError("Пользователь не найден")

        item = self.repository.get_menu_item_by_id(item_id)
        if not item:
            raise NotFoundError("Блюдо не найдено")

        if not item.is_available:
            raise ValueError("Блюдо недоступно")

        order_id = self.repository.save_order(user_id, item_id, quantity, status="processing")

        # Тяжёлые операции - в фоне. .delay() только кладёт задачу в очередь (Redis)
        # и сразу возвращает управление, выполнит задачу воркер Celery.
        generate_order_pdf.delay(order_id)
        send_order_email.delay(order_id, user.email)
        # Телефон при регистрации необязателен: нет телефона - не отправляем SMS.
        if user.phone:
            send_order_sms.delay(order_id, user.phone)

        return order_id

    @service_span("OrderService.pay_order")
    def pay_order(self, order_id: int, current_user):
        """Проверить право оплаты и передать атомарное списание репозиторию.

        current_user получен из JWT, а order_id передан в URL. Оплатить можно
        собственный заказ в processing; повтор уже paid возвращает тот же заказ.
        Возвращаемый объект используется для ответа Swagger со статусом paid.
        """
        order = self.repository.get_order_by_id(order_id)
        if order is None:
            raise NotFoundError("Заказ не найден")
        if order.user_id != current_user.id:
            raise AccessDeniedError("Нельзя оплатить чужой заказ")
        bind_order(order)
        if order.status == "paid":
            # Повтор запроса не должен ещё раз списывать деньги или создавать событие.
            return order
        if order.status != "processing":
            raise ValueError("Этот заказ нельзя оплатить")
        item = self.repository.get_menu_item_by_id(order.item_id)
        if item is None:
            raise NotFoundError("Блюдо не найдено")
        if not item.is_available:
            raise ValueError("Блюдо недоступно")
        # В репозитории списание, статус и outbox фиксируются одной транзакцией.
        # Кухня и доставка начнут обработку позже, после отправки события брокеру.
        self.repository.pay_order(order, item.price * order.quantity)
        return order

    def count_orders_by_day(self, day) -> int:
        """Статистика: сколько заказов сделано за день (считает периодическая задача)."""
        return self.repository.count_orders_by_day(day)

    def get_kitchen_orders(self) -> list:
        """Вернуть оплаченные заказы для ручки просмотра повара в Swagger.

        Этот список читает orders. Собственный результат обработки событий
        кухней хранится отдельно в kitchen_orders и виден в её логах/БД.
        """
        return self.repository.get_orders_by_status("paid")

    @service_span("OrderService.cancel_order")
    def cancel_order(self, order_id: int, current_user):
        """
        Отменяет заказ. Проверяет, что заказ принадлежит текущему пользователю.
        NotFoundError - заказа нет, AccessDeniedError - заказ чужой,
        ValueError - заказ уже нельзя отменить.

        Здесь ручная отмена ещё неоплаченного processing, поэтому возвращать
        деньги не нужно. Отмену оплаченного заказа из-за отказа доставки
        выполняет compensate_payment в consumer.py как шаг Saga.
        """
        order = self.repository.get_order_by_id(order_id)
        if order is None:
            raise NotFoundError("Заказ не найден")

        # Защита от IDOR: order_id пришёл от клиента, ему нельзя верить.
        # Отменить можно только свой заказ.
        if order.user_id != current_user.id:
            raise AccessDeniedError("Нельзя отменить чужой заказ")

        if order.status != "processing":
            raise ValueError("Отменить можно только неоплаченный заказ")

        bind_order(order)
        order.status = "cancelled"
        self.repository.update_order(order)
        return order
