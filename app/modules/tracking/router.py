"""WebSocket с JWT, снимками состояния, проверкой соединения и сроком токена."""
import asyncio
import time
from pathlib import Path

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from starlette.concurrency import run_in_threadpool

from app.core.config import settings
from app.core.practice_logging import practice_logger
from app.database import SessionLocal
from app.modules.tracking.repository import TrackingRepository
from app.modules.tracking.service import TrackingDenied, TrackingService

router = APIRouter()
logger = practice_logger("websocket")


def read_state(order_id, token=None, user_id=None):
    """Открыть короткую сессию БД: проверить JWT либо перечитать состояние владельца.

    Синхронная работа БД вызывается через run_in_threadpool, чтобы не занимать
    цикл WebSocket ожиданием SQL. На всё время подключения сессия не удерживается.
    """
    with SessionLocal() as db:
        service = TrackingService(TrackingRepository(db))
        if token is not None:
            return service.authenticate(token, order_id)
        return service.snapshot(order_id, user_id)


@router.get("/tracking", summary="Открыть отслеживание заказа")
def tracking_page():
    """Выдать простой HTML-клиент с полями access-токена и ID своего заказа."""
    return FileResponse(Path(__file__).parent / "static/index.html", headers={"Cache-Control": "no-store"})


@router.websocket("/ws/orders/{order_id}")
async def track(websocket: WebSocket, order_id: int):
    """Держать соединение владельца заказа и отправлять реальные изменения.

    Первое сообщение клиента — {"token": "access-токен"}, ожидание до 5 секунд.
    Затем сервер отправляет snapshot, новые состояния update и служебные ping.
    Клиент отвечает {"type": "pong"}. Истечение JWT даёт закрытие 4403,
    отсутствие pong — 4408. finally освобождает очередь и задачи подключения.
    """
    await websocket.accept()
    hub = websocket.app.state.tracking
    queue = hub.add(order_id)
    incoming = None
    updates = None
    try:
        auth = await asyncio.wait_for(websocket.receive_json(), timeout=5)
        user_id, expiry, snapshot = await run_in_threadpool(read_state, order_id, auth.get("token", ""))
        await asyncio.wait_for(hub.ready.wait(), timeout=3)
        # Подписка существовала до чтения снимка. Версии убирают накопленные дубли.
        last_version = snapshot["version"]
        await asyncio.wait_for(websocket.send_json({"type": "snapshot", **snapshot}), timeout=3)
        incoming = asyncio.create_task(websocket.receive_json())
        updates = asyncio.create_task(queue.get())
        next_ping = time.monotonic() + settings.WS_PING_INTERVAL
        waiting_until = None
        while True:
            if time.time() >= expiry:
                raise TrackingDenied("Срок токена истёк. Войдите снова")
            deadline = waiting_until if waiting_until is not None else next_ping
            # Одновременно ждём входящий pong и событие из локальной очереди.
            # Таймаут будит цикл для ping, проверки pong или истечения токена.
            done, _ = await asyncio.wait(
                [incoming, updates], timeout=max(0, min(deadline - time.monotonic(), expiry - time.time())),
                return_when=asyncio.FIRST_COMPLETED,
            )
            if incoming in done:
                data = incoming.result()
                if data.get("type") == "pong" and waiting_until is not None:
                    waiting_until = None
                    next_ping = time.monotonic() + settings.WS_PING_INTERVAL
                incoming = asyncio.create_task(websocket.receive_json())
            if updates in done:
                data = updates.result()
                # Повторно проверяем владельца и блокировку при каждом обновлении.
                current = await run_in_threadpool(read_state, order_id, None, user_id)
                # Уведомление — повод прочитать БД. Отправляем свежий снимок,
                # а не доверяем порядку сообщений и статусу из самого Redis.
                if current["version"] > last_version or data.get("type") == "resync":
                    last_version = max(last_version, current["version"])
                    await asyncio.wait_for(websocket.send_json({"type": "update", **current}), timeout=3)
                updates = asyncio.create_task(queue.get())
            if waiting_until is not None and time.monotonic() >= waiting_until:
                await websocket.close(code=4408, reason="Нет ответа pong")
                return
            if waiting_until is None and time.monotonic() >= next_ping:
                await run_in_threadpool(read_state, order_id, None, user_id)
                await asyncio.wait_for(websocket.send_json({"type": "ping"}), timeout=3)
                waiting_until = time.monotonic() + settings.WS_PONG_TIMEOUT
    except TrackingDenied as error:
        logger.info("Отказ в подписке: заказ %s, причина %s", order_id, error)
        await websocket.close(code=4403, reason=str(error))
    except (asyncio.TimeoutError, ValueError, TypeError, AttributeError):
        await websocket.close(code=4408, reason="Не удалось открыть подписку. Проверьте токен и Redis")
    except WebSocketDisconnect:
        pass
    finally:
        # Клиент мог закрыть вкладку в любой момент. Удаляем его подписку
        # и дожидаемся отмены задач, чтобы они не продолжали работать в фоне.
        hub.remove(queue)
        tasks = [task for task in (incoming, updates) if task is not None]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
