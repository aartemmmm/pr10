"""Точка входа Docker-сервиса delivery-consumer: слушает order.paid.

Через общий consumer.py назначает курьера либо сохраняет DeliveryFailed.
Этот процесс читает delivery_queue. Отдельный delivery_server.py обслуживает
прямые gRPC-запросы доставки; здесь обрабатываются сообщения RabbitMQ.
"""
import asyncio

from app.workers.consumer import run_consumer


if __name__ == "__main__":
    # Роль delivery выбирает подписку и префикс логов [Delivery].
    asyncio.run(run_consumer("delivery"))
