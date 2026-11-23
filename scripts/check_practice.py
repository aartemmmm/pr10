"""Проверка API, двух реплик, gRPC, ошибок доступа и поискового индекса."""
import asyncio
import json
import os
from datetime import datetime, timedelta, timezone

import httpx
from jose import jwt
from sqlalchemy import text
from websockets.asyncio.client import connect
from websockets.exceptions import ConnectionClosed

from app.core.config import settings
from app.core.jwt import ALGORITHM, create_access_token, create_refresh_token
from app.core.order_updates import publisher
from app.database import SessionLocal
from app.models import Order, User
from app.modules.search.repository import sync_menu

BASE = "http://api:8000"
SECOND = "http://api-second:8000"


async def receive_state(socket, expected):
    while True:
        message = json.loads(await asyncio.wait_for(socket.recv(), 12))
        if message["type"] == "ping":
            await socket.send(json.dumps({"type": "pong"}))
        elif expected(message):
            return message


async def rejected(token, order_id, expected=4403):
    async with connect(f"ws://api:8000/ws/orders/{order_id}") as socket:
        await socket.send(json.dumps({"token": token}))
        try:
            await socket.recv()
        except ConnectionClosed as error:
            assert error.code == expected, (error.code, expected)
        else:
            raise AssertionError("Подключение должно быть отклонено")


async def check():
    async with httpx.AsyncClient(base_url=SECOND, timeout=15) as api:
        async def request(method, path, token=None, **kwargs):
            response = await api.request(method, path, headers={"Authorization": f"Bearer {token}"} if token else {}, **kwargs)
            assert response.status_code == 200, (path, response.status_code, response.text)
            return response.json()

        async def login(role):
            return (await request("POST", "/auth/login", json={
                "email": f"{role}@example.com", "password": f"{role}1234",
            }))["access_token"]

        student, courier, cook = [await login(role) for role in ("student", "courier", "cook")]
        with SessionLocal() as db:
            user_id = db.query(User.id).filter_by(email="student@example.com").scalar()
            other = db.query(User.id).filter_by(email="other@example.com").scalar()
        item = (await request("GET", "/menu/items"))[0]["id"]
        order_id = (await request("POST", "/orders/create", student, json={"item_id": item, "quantity": 1}))["order_id"]

        await rejected("wrong", order_id)
        await rejected("", order_id)
        await rejected(create_refresh_token(user_id), order_id)
        await rejected(create_access_token(other), order_id)
        await rejected(student, 2147483647)
        expired = jwt.encode({"sub": str(user_id), "type": "access", "exp": datetime.now(timezone.utc) - timedelta(seconds=5)}, settings.SECRET_KEY, algorithm=ALGORITHM)
        await rejected(expired, order_id)

        async with connect(f"ws://api:8000/ws/orders/{order_id}") as socket:
            await socket.send(json.dumps({"token": student}))
            initial = await receive_state(socket, lambda s: s["type"] == "snapshot")
            assert initial["status"] == "processing"
            await request("POST", f"/orders/{order_id}/pay", student)
            assigned = await receive_state(socket, lambda s: s.get("delivery_status") == "in_progress")
            assert assigned["version"] > initial["version"]
            assert assigned["delivery_id"]
            # Курьер занят: второй оплаченный заказ отменится через Saga.
            failure = (await request("POST", "/orders/create", student, json={"item_id": item, "quantity": 1}))["order_id"]
            async with connect(f"ws://api:8000/ws/orders/{failure}") as failed_socket:
                await failed_socket.send(json.dumps({"token": student}))
                await receive_state(failed_socket, lambda s: s["type"] == "snapshot")
                await request("POST", f"/orders/{failure}/pay", student)
                await receive_state(failed_socket, lambda s: s.get("status") == "cancelled")
            await request("PATCH", f"/delivery/{assigned['delivery_id']}/complete", courier)
            final = await receive_state(socket, lambda s: s.get("status") == "delivered")
            assert final["delivery_status"] == "completed"

        # На новом соединении приходит актуальное состояние после пропущенных событий.
        async with connect(f"ws://api:8000/ws/orders/{order_id}") as socket:
            await socket.send(json.dumps({"token": student}))
            restored = await receive_state(socket, lambda s: s["type"] == "snapshot")
            assert restored["status"] == "delivered"
            # Задержавшееся уведомление не должно откатить уже показанное состояние.
            publisher.publish("order_updates", json.dumps({"order_id": order_id, "version": 0, "status": "processing"}))
            try:
                await asyncio.wait_for(socket.recv(), .3)
            except asyncio.TimeoutError:
                pass
            else:
                raise AssertionError("Старое сообщение не должно повторно менять статус")
        short_token = jwt.encode({"sub": str(user_id), "type": "access", "exp": datetime.now(timezone.utc) + timedelta(seconds=3)}, settings.SECRET_KEY, algorithm=ALGORITHM)
        async with connect(f"ws://api:8000/ws/orders/{order_id}") as socket:
            await socket.send(json.dumps({"token": short_token}))
            await receive_state(socket, lambda s: s["type"] == "snapshot")
            try:
                await asyncio.wait_for(socket.recv(), 5)
            except ConnectionClosed as error:
                assert error.code == 4403
            else:
                raise AssertionError("Истечение токена должно закрыть открытое соединение")
        print("Две реплики, оплата, назначение, Saga, завершение gRPC и восстановление снимка: пройдено", flush=True)

        for path in ("/search?min_price=300&max_price=100", "/search?page=500&size=50"):
            response = await api.get(path)
            assert response.status_code == 400
        assert (await api.get("/search?min_price=-1")).status_code == 422
        exact = await request("GET", "/search", params={"q": "сырники"})
        assert exact["items"][0]["name"] == "Сырники"
        morph = await request("GET", "/search", params={"q": "сырником"})
        assert any(i["name"] == "Сырники" for i in morph["items"])
        typo = await request("GET", "/search", params={"q": "сырнки"})
        assert typo["total"] > 0
        filtered = await request("GET", "/search", params={"category": "Десерты", "max_price": 170, "size": 1})
        assert filtered["total"] == 1 and filtered["items"][0]["name"] == "Сырники"
        assert sum(f["count"] for f in filtered["facets"]["categories"]) == filtered["total"]
        suggestions = await request("GET", "/search/suggest", params={"q": "сыр"})
        assert "сырники" in suggestions["suggestions"]
        assert not (await request("GET", "/search/suggest"))["suggestions"]
        assert not (await request("GET", "/search", params={"q": "совсемнеизвестно"}))["items"]
        await request("PATCH", f"/menu/items/{item}", cook, json={"description": None})
        await asyncio.to_thread(sync_menu)
        assert "description" in (await request("GET", "/search"))["items"][0]
        with SessionLocal() as db:
            assert db.execute(text("SELECT pg_try_advisory_xact_lock(840321)")).scalar()
            assert await asyncio.to_thread(sync_menu) == "Синхронизация уже выполняется"
            db.rollback()
        assert (await asyncio.to_thread(sync_menu)).startswith("Проиндексировано блюд:")
        print("Поиск, морфология, опечатка, фильтры, фасеты, подсказки и очистка описания: пройдено", flush=True)


async def heartbeat():
    with SessionLocal() as db:
        user = db.query(User).filter_by(email="student@example.com").one()
        order = db.query(Order).filter_by(user_id=user.id).first()
        token = create_access_token(user.id)
        order_id = order.id
    async with connect(f"ws://api:8000/ws/orders/{order_id}") as socket:
        await socket.send(json.dumps({"token": token}))
        await socket.recv()
        ping = json.loads(await asyncio.wait_for(socket.recv(), settings.WS_PING_INTERVAL + 3))
        assert ping["type"] == "ping"
        # Не отвечаем pong, проверяем явное закрытие.
        try:
            await asyncio.wait_for(socket.recv(), settings.WS_PONG_TIMEOUT + 3)
        except ConnectionClosed as error:
            assert error.code == 4408
        else:
            raise AssertionError("Нет закрытия после отсутствующего pong")
    print("Проверка ping и закрытие без pong: пройдено")


if __name__ == "__main__":
    asyncio.run(heartbeat() if os.environ.get("CHECK_HEARTBEAT") else check())
