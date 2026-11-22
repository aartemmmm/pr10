"""Создание exchange, очередей и DLQ без запуска consumer'ов."""
import asyncio

from app.core.rabbitmq import declare_topology, get_connection


async def setup() -> None:
    """Подготовить обменники, очереди, привязки и DLQ отдельной командой.

    Команда python -m app.workers.dlq_setup завершается после настройки.
    Она не читает сообщения. Те же объявления выполняются при запуске
    потребителей и отправке событий, поэтому обычный Compose готовит их сам.
    """
    connection = await get_connection()
    async with connection:
        channel = await connection.channel()
        await declare_topology(channel)
        print("DLQ настроена: kitchen_dlq, delivery_dlq, orders_dlq.", flush=True)


if __name__ == "__main__":
    asyncio.run(setup())
