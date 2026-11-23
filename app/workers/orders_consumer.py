"""Точка входа Docker-сервиса orders-consumer: слушает delivery.failed.

При отказе доставки общий код consumer.py возвращает деньги и отменяет заказ.
Очередь — orders_queue, префикс сообщений в логах — [Orders].
"""
import asyncio

from app.workers.consumer import run_consumer


if __name__ == "__main__":
    # Роль orders выбирает обработчик compensate_payment в общей save_event.
    asyncio.run(run_consumer("orders"))
