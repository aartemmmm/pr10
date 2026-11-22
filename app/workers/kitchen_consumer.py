"""Точка входа Docker-сервиса kitchen: слушает оплату и отмену заказа.

Общий код подключения и обработки находится в consumer.py. Эта команда
выбирает роль kitchen, а значит очередь kitchen_queue и логи [Kitchen].
"""
import asyncio

from app.workers.consumer import run_consumer


if __name__ == "__main__":
    # asyncio.run запускает цикл обработки асинхронных сообщений RabbitMQ.
    asyncio.run(run_consumer("kitchen"))
