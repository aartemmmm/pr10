"""Одна подписка Pub/Sub на процесс и ограниченные очереди подключений."""
import asyncio
import json
from contextlib import suppress

from redis.asyncio import Redis
from redis.exceptions import RedisError

from app.core.config import settings
from app.core.practice_logging import practice_logger

logger = practice_logger("tracking")


class TrackingHub:
    """Одна подписка Redis и набор локальных WebSocket-очередей одной реплики API.

    У второй реплики свой Hub: Redis доставляет публикацию обеим репликам,
    каждая направляет её только подключениям, которые обслуживает сама.
    """
    def __init__(self):
        """Создать реестр подключений и флаг подтверждённой подписки Redis."""
        self.connections = {}
        self.ready = asyncio.Event()

    def add(self, order_id):
        """Зарегистрировать ограниченную очередь клиента для указанного заказа."""
        queue = asyncio.Queue(maxsize=32)
        self.connections[queue] = order_id
        logger.info("Подключение %s, заказ %s", id(queue), order_id)
        return queue

    def remove(self, queue):
        """Освободить очередь после отключения WebSocket."""
        order_id = self.connections.pop(queue, None)
        logger.info("Отключение %s, заказ %s", id(queue), order_id)

    def dispatch(self, message):
        """Раздать уведомление локальным очередям нужного заказа без сетевых ожиданий.

        resync без order_id относится ко всем подключениям: например, после
        восстановления Redis каждый клиент должен заново прочитать состояние.
        """
        recipients = 0
        for queue, order_id in tuple(self.connections.items()):
            if message.get("order_id", order_id) != order_id:
                continue
            if queue.full():
                # Снимок заменит накопившуюся историю у медленного получателя.
                while not queue.empty():
                    queue.get_nowait()
                queue.put_nowait({"type": "resync"})
            else:
                queue.put_nowait(message)
            recipients += 1
        logger.info("Рассылка заказа %s, версия %s, получателей %s", message.get("order_id", "все"), message.get("version", "снимок"), recipients)

    async def listen(self):
        """Слушать order_updates, восстанавливать подписку и запускать обновление снимков.

        После подтверждения подписки ready разрешает открывать отслеживание.
        При обрыве повторяем подключение через секунду; пропущенную историю
        Pub/Sub не вернёт, поэтому восстановление сопровождается resync из БД.
        """
        async with Redis.from_url(settings.REDIS_URL) as client:
            while True:
                try:
                    async with client.pubsub() as pubsub:
                        await pubsub.subscribe("order_updates")
                        # Подтверждение подписки приходит в том же соединении.
                        while True:
                            message = await pubsub.get_message(ignore_subscribe_messages=False, timeout=1)
                            if message and message["type"] == "subscribe":
                                break
                        self.ready.set()
                        logger.info("Подписка на Redis order_updates восстановлена")
                        self.dispatch({"type": "resync"})
                        async for message in pubsub.listen():
                            if message["type"] == "message":
                                try:
                                    value = json.loads(message["data"])
                                    if isinstance(value, dict) and isinstance(value.get("order_id"), int) and isinstance(value.get("version"), int):
                                        self.dispatch(value)
                                except (ValueError, TypeError):
                                    logger.warning("Пропущено некорректное обновление заказа")
                except (RedisError, OSError):
                    self.ready.clear()
                    logger.warning("Подписка Redis недоступна, повтор через секунду")
                    await asyncio.sleep(1)

    async def start(self):
        """При запуске FastAPI создать фоновую задачу чтения Redis."""
        self.task = asyncio.create_task(self.listen())

    async def stop(self):
        """При остановке FastAPI отменить задачу и закрыть ресурсы подписки."""
        self.task.cancel()
        with suppress(asyncio.CancelledError):
            await self.task
        self.ready.clear()
